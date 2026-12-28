"""What the Admin's hub does with each message from a team member PC (T4, ADR-0055).

- ``reply``: a member PC sends the reply to its invitation (the code, its PC code, its name and its
  own public key). The invitation then waits for the **Admin's press** (Settings › Invitations ›
  Make their licence); nothing is signed automatically. The owner gets a notification.
- ``licence``: the member PC asks whether its licence is ready; the hub hands it over once the Admin
  made it, and only to the PC whose key sent the reply.
- ``checkin``: a member PC with a licence reports in (version and a few counts). The hub answers
  ACTIVE, REVOKED or EXPIRED, signed with the Admin key and tied to the time the PC sent.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.audit import SYSTEM, record
from tubeforge.db.models import Invitation, Licence, User
from tubeforge.notifications import notify_owners
from tubeforge.secrets import SecretBox, aad
from tubeforge.team import hub, invite, machine
from tubeforge.team import licence as lic

LICENCE_SEAL_PURPOSE = "team.licence_token"  # the same seal as api/v1/team.py
REPORT_KEYS = ("channels", "projects", "uploads_7d")


class RefusedError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _key(body: dict[str, Any]) -> bytes:
    try:
        key = hub.unb64(str(body.get("pc_key", "")))
    except ValueError as exc:
        raise RefusedError(422, "BAD_KEY", "The PC key is not readable.") from exc
    if len(key) != 32:
        raise RefusedError(422, "BAD_KEY", "The PC key is not readable.")
    return key


def _signed_by(key: bytes, body: dict[str, Any], now: datetime) -> None:
    if not hub.fresh(str(body.get("ts", "")), now):
        raise RefusedError(
            409,
            "CLOCK",
            "This PC's clock is more than 15 minutes off. Set the date and time, then try again.",
        )
    if not hub.verify(key, body):
        raise RefusedError(403, "BAD_SIGNATURE", "The message was not signed by this PC.")


def _open(row: Invitation, now: datetime) -> str:
    if row.accepted_at:
        return "ACCEPTED"
    if row.cancelled_at:
        return "CANCELLED"
    return "EXPIRED" if row.expires_at <= now else "INVITED"


def reply(db: Session, body: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    when = now or datetime.now(UTC)
    key = _key(body)
    _signed_by(key, body, when)
    try:
        got = invite.read_reply(str(body.get("reply", "")))
    except invite.InviteError as exc:
        raise RefusedError(422, exc.code, exc.message) from exc
    row = db.scalar(select(Invitation).where(Invitation.code_hash == invite.code_hash(got.code)))
    if row is None:
        raise RefusedError(404, "INVITATION_UNKNOWN", "Your Admin's PC has no invitation with that code.")
    status = _open(row, when)
    if status != "INVITED":
        raise RefusedError(
            409, f"INVITATION_{status}", f"This invitation is {status.lower()}. Ask your Admin for a new one."
        )
    if row.reply_pc_key is not None and row.reply_pc_key != key:
        raise RefusedError(409, "REPLY_OTHER_PC", "This invitation was already answered from another PC.")
    first = row.reply_pc_key is None
    row.reply_at, row.reply_pc_code, row.reply_pc_key = when, got.pc_code, key
    row.pc_name = got.pc_name or row.pc_name
    db.flush()
    if first:
        user = db.get(User, row.user_id)
        name = user.display_name if user else "A team member"
        record(
            db, actor=SYSTEM, action="invitation.replied", entity_type="invitation", entity_id=str(row.id),
            details={"pc": machine.pretty(got.pc_code), "pc_name": got.pc_name, "via": "hub"},
        )  # fmt: skip
        notify_owners(
            db, event_type="team.reply_waiting", severity="INFO",
            title=f"{name} is waiting for their licence",
            body=f"{name}'s PC ({got.pc_name or machine.pretty(got.pc_code)}) answered the invitation. "
            "Open Settings › Invitations and press Make their licence.",
            dedup_key=f"team.reply:{row.id}", link="/settings#invitations",
            entity_type="invitation", entity_id=row.id, now=when,
        )  # fmt: skip
    return {"status": "WAITING"}


def licence(db: Session, box: SecretBox, body: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    when = now or datetime.now(UTC)
    key = _key(body)
    _signed_by(key, body, when)
    row = db.scalar(select(Invitation).where(Invitation.code_hash == str(body.get("code_hash", ""))))
    if row is None or row.reply_pc_key != key:
        raise RefusedError(
            404, "INVITATION_UNKNOWN", "Your Admin's PC has no answer from this PC for that code."
        )
    status = _open(row, when)
    if status in ("CANCELLED", "EXPIRED"):
        return {"status": status}
    if status != "ACCEPTED" or row.licence_id is None:
        return {"status": "WAITING"}
    found = db.get(Licence, row.licence_id)
    if found is None or found.token_enc is None or found.key_id is None:
        return {"status": "WAITING"}
    if found.revoked_at is not None:
        return {"status": "REVOKED"}
    token = box.open(
        found.token_enc, key_id=found.key_id, purpose=LICENCE_SEAL_PURPOSE,
        associated=aad("licences", "token_enc", str(found.id)),
    ).decode()  # fmt: skip
    return {"status": "READY", "licence": token}


def _report(raw: Any) -> dict[str, int]:
    if not isinstance(raw, dict):
        return {}
    return {k: int(v) for k, v in raw.items() if k in REPORT_KEYS and isinstance(v, int) and 0 <= v < 10**7}


def checkin(db: Session, box: SecretBox, body: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    when = now or datetime.now(UTC)
    key = _key(body)
    try:
        licence_id = uuid.UUID(str(body.get("licence_id", "")))
    except ValueError as exc:
        raise RefusedError(422, "BAD_LICENCE", "The licence id is not readable.") from exc
    row = db.get(Licence, licence_id)
    if row is None:
        status = "UNKNOWN"
    else:
        if row.machine_id != machine.normalise(str(body.get("pc", ""))):
            raise RefusedError(409, "LICENCE_OTHER_PC", "This licence is for another PC.")
        if row.pc_public_key is not None and row.pc_public_key != key:
            raise RefusedError(
                403, "PC_KEY_CHANGED", "This PC's key is not the one your Admin knows. Ask your Admin."
            )
        _signed_by(key, body, when)
        if row.pc_public_key is None:  # a licence made by PC code: learn this PC's key at its first check-in
            row.pc_public_key = key
        row.last_seen_at = when
        row.last_version = str(body.get("version", ""))[:40] or None
        row.last_report = _report(body.get("report"))
        status = (
            "REVOKED" if row.revoked_at
            else "EXPIRED" if row.expires_at and row.expires_at <= when
            else "ACTIVE"
        )  # fmt: skip
        db.flush()
    answer = {
        "licence_id": str(licence_id), "status": status, "ts": hub.now_iso(when),
        "echo": str(body.get("ts", "")),
        "admin_key": lic.fingerprint(lic.admin_public_key(db) or b""),
    }  # fmt: skip
    return hub.signed(lic.signing_key(db, box), answer)
