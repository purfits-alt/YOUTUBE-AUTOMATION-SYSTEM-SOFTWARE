"""What the Admin's hub does with each message from a team member PC (T4, ADR-0055).

- ``reply``: a member PC sends the reply to its invitation (the code, its PC code, its name and its
  own public key). The invitation then waits for the **Admin's press** (Settings › Invitations ›
  Make their licence); nothing is signed automatically. The owner gets a notification.
- ``licence``: the member PC asks whether its licence is ready; the hub hands it over once the Admin
  made it, and only to the PC whose key sent the reply.
- ``checkin``: a member PC with a licence reports in (version and a few counts). The hub answers
  ACTIVE, REVOKED or EXPIRED, signed with the Admin key and tied to the time the PC sent. Since T5 the
  answer also carries where each of the member's channels stands in the client portal.
- ``channel_request`` (T5): a member PC sends one of its channels for approval. The owner approves
  it on the Admin PC (Users › *person* › Client portal); the answer is signed like a check-in.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.audit import SYSTEM, record
from tubeforge.db.models import ChannelRequest, Invitation, Licence, User
from tubeforge.notifications import notify_owners
from tubeforge.secrets import SecretBox, aad
from tubeforge.team import hub, invite, machine
from tubeforge.team import licence as lic

LICENCE_SEAL_PURPOSE = "team.licence_token"  # the same seal as api/v1/team.py
REPORT_KEYS = ("channels", "projects", "uploads_7d", "videos_made", "videos_approved", "videos_published")
WORK_KEYS = ("made", "approved", "published")
MAX_PORTAL = 50  # channels per member PC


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


def _count(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 10**7


def _report(raw: Any) -> dict[str, Any]:
    """Only known counts are kept: totals, and since T5 the work per channel (made/approved/published)."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {k: int(v) for k, v in raw.items() if k in REPORT_KEYS and _count(v)}
    per = raw.get("per_channel")
    if isinstance(per, dict):
        kept = {
            str(ytid)[:64]: {k: int(v) for k, v in work.items() if k in WORK_KEYS and _count(v)}
            for ytid, work in list(per.items())[:MAX_PORTAL]
            if isinstance(work, dict)
        }
        if kept:
            out["per_channel"] = kept
    return out


def portal(db: Session, row: Licence) -> dict[str, str]:
    """Where each of this member's channels stands: YouTube channel id → status."""
    found = db.scalars(select(ChannelRequest).where(ChannelRequest.user_id == row.user_id))
    return {r.youtube_channel_id: r.status for r in found}


def _member(db: Session, body: dict[str, Any], now: datetime) -> tuple[uuid.UUID, Licence | None, bytes]:
    """Check a member PC's signed message about its licence. Returns (licence id, row or None, key)."""
    key = _key(body)
    try:
        licence_id = uuid.UUID(str(body.get("licence_id", "")))
    except ValueError as exc:
        raise RefusedError(422, "BAD_LICENCE", "The licence id is not readable.") from exc
    row = db.get(Licence, licence_id)
    if row is None:
        return licence_id, None, key
    if row.machine_id != machine.normalise(str(body.get("pc", ""))):
        raise RefusedError(409, "LICENCE_OTHER_PC", "This licence is for another PC.")
    if row.pc_public_key is not None and row.pc_public_key != key:
        raise RefusedError(
            403, "PC_KEY_CHANGED", "This PC's key is not the one your Admin knows. Ask your Admin."
        )
    _signed_by(key, body, now)
    if row.pc_public_key is None:  # a licence made by PC code: learn this PC's key at its first message
        row.pc_public_key = key
    return licence_id, row, key


def _status(row: Licence | None, now: datetime) -> str:
    if row is None:
        return "UNKNOWN"
    if row.revoked_at:
        return "REVOKED"
    return "EXPIRED" if row.expires_at and row.expires_at <= now else "ACTIVE"


def _answer(
    db: Session, box: SecretBox, body: dict[str, Any],
    licence_id: uuid.UUID, row: Licence | None, now: datetime,
) -> dict[str, Any]:  # fmt: skip
    answer: dict[str, Any] = {
        "licence_id": str(licence_id), "status": _status(row, now), "ts": hub.now_iso(now),
        "echo": str(body.get("ts", "")),
        "admin_key": lic.fingerprint(lic.admin_public_key(db) or b""),
        "portal": portal(db, row) if row is not None else {},
    }  # fmt: skip
    return hub.signed(lic.signing_key(db, box), answer)


def checkin(db: Session, box: SecretBox, body: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    when = now or datetime.now(UTC)
    licence_id, row, _ = _member(db, body, when)
    if row is not None:
        row.last_seen_at = when
        row.last_version = str(body.get("version", ""))[:40] or None
        row.last_report = _report(body.get("report"))
        db.flush()
    return _answer(db, box, body, licence_id, row, when)


def channel_request(
    db: Session, box: SecretBox, body: dict[str, Any], now: datetime | None = None
) -> dict[str, Any]:
    """A member PC sends one of its channels for approval (T5). Sending again is harmless; a REJECTED
    or REMOVED channel sent again waits for the owner once more."""
    when = now or datetime.now(UTC)
    licence_id, row, _ = _member(db, body, when)
    if row is None or _status(row, when) != "ACTIVE":
        raise RefusedError(403, "LICENCE_NOT_ACTIVE", "This PC's licence is not active. Ask your Admin.")
    raw = body.get("channel")
    if not isinstance(raw, dict):
        raise RefusedError(422, "BAD_CHANNEL", "The channel is not readable.")
    ytid, title = str(raw.get("youtube_channel_id", "")).strip(), str(raw.get("title", "")).strip()
    plain = ytid.replace("-", "").replace("_", "")
    if not (ytid.startswith("UC") and 10 <= len(ytid) <= 40 and plain.isalnum()):
        raise RefusedError(422, "BAD_CHANNEL", "Connect the channel to YouTube first, then send it.")
    handle = str(raw.get("handle") or "").strip()[:100] or None
    found = db.scalar(
        select(ChannelRequest).where(
            ChannelRequest.user_id == row.user_id, ChannelRequest.youtube_channel_id == ytid
        )
    )
    count = len(portal(db, row))
    if found is None and count >= MAX_PORTAL:
        raise RefusedError(409, "TOO_MANY_CHANNELS", "This PC already has 50 channels in the client portal.")
    fresh_wait = found is None or found.status in ("REJECTED", "REMOVED")
    if found is None:
        found = ChannelRequest(
            id=uuid.uuid4(), user_id=row.user_id, licence_id=row.id, youtube_channel_id=ytid
        )
        db.add(found)
    found.title, found.handle, found.licence_id = title[:200] or ytid, handle, row.id
    if fresh_wait:
        found.status, found.requested_at, found.decided_at, found.decided_by = "PENDING", when, None, None
        found.owner_confirmed = False
    db.flush()
    if fresh_wait:
        user = db.get(User, row.user_id)
        name = user.display_name if user else "A team member"
        record(
            db, actor=SYSTEM, action="channel_request.sent", entity_type="channel_request",
            entity_id=str(found.id),
            details={"youtube_channel_id": ytid, "title": found.title, "user": str(row.user_id)},
        )  # fmt: skip
        notify_owners(
            db, event_type="team.channel_waiting", severity="INFO",
            title=f"{name} sent a channel for approval",
            body=f"{name} sent the channel “{found.title}”. Open Settings › Users and roles › {name} › "
            "Client portal to approve it.",
            dedup_key=f"team.channel:{found.id}:{when.date().isoformat()}", link="/settings#team-channels",
            entity_type="channel_request", entity_id=found.id, now=when,
        )  # fmt: skip
    return _answer(db, box, body, licence_id, row, when)
