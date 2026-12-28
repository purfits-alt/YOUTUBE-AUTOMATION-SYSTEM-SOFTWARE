"""A team member PC and its Admin's hub (T4, ADR-0055).

- ``join``: the member types the invitation code and the hub address from the invitation e-mail;
  this PC sends its reply (signed with its own key) to the hub and waits.
- ``poll_join``: every 10 minutes (and on "Check now") it asks whether the Admin made the licence;
  once ready, the lock screen shows it filled in, and the member chooses their password.
- ``checkin``: with a licence from a hub, the PC checks in at least every 6 hours. A REVOKED answer
  locks the PC at once (its work stays on it). Without a good check-in for 7 days the PC locks
  until it reaches the hub again (``pc.state``).
"""

from __future__ import annotations

import platform
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge.config import Settings
from tubeforge.db.models import Channel, HubJoin, InstalledLicence, UploadJob, VideoProject
from tubeforge.secrets import SecretBox, aad
from tubeforge.team import hub, invite, machine
from tubeforge.team.hub import HubError

CODE_PURPOSE = "team.hub_join_code"


def _pc(settings: Settings) -> str:
    return machine.this_pc(settings.env)


def _client(address: str) -> hub.HubClient:
    return hub.CLIENT_FACTORY(address)


def _code(box: SecretBox, row: HubJoin) -> str:
    return box.open(
        row.code_enc, key_id=row.key_id, purpose=CODE_PURPOSE, associated=aad("hub_join", "code_enc", 1)
    ).decode()


def join(
    db: Session, box: SecretBox, settings: Settings, code: str, address: str, now: datetime | None = None
) -> HubJoin:  # fmt: skip
    """Send this PC's reply to the Admin's hub. Raises InviteError / HubError with a plain message."""
    when = now or datetime.now(UTC)
    target = hub.normalise(address)
    reply = invite.make_reply(code, _pc(settings), platform.node() or "PC")
    key, public = hub.pc_signer(db, box)
    _client(target).post(
        "reply", hub.signed(key, {"reply": reply, "pc_key": hub.b64(public), "ts": hub.now_iso(when)})
    )
    sealed = box.seal(
        invite.normalise(code).encode(), purpose=CODE_PURPOSE, associated=aad("hub_join", "code_enc", 1)
    )
    row = db.get(HubJoin, 1) or HubJoin(id=1)
    row.hub, row.code_enc, row.key_id = target, sealed.ciphertext, sealed.key_id
    row.sent_at, row.last_poll_at, row.status, row.problem, row.licence = when, None, "WAITING", None, None
    db.add(row)
    db.flush()
    return row


def poll_join(db: Session, box: SecretBox, now: datetime | None = None) -> HubJoin | None:
    """Ask the hub whether the licence is ready. Keeps the outcome (or the problem) on the row."""
    row = db.get(HubJoin, 1)
    if row is None or row.status != "WAITING":
        return row
    when = now or datetime.now(UTC)
    key, public = hub.pc_signer(db, box)
    body = {
        "code_hash": invite.code_hash(_code(box, row)),
        "pc_key": hub.b64(public),
        "ts": hub.now_iso(when),
    }
    row.last_poll_at = when
    try:
        out = _client(row.hub).post("licence", hub.signed(key, body))
    except HubError as exc:
        row.problem = exc.message
        db.flush()
        return row
    status = str(out.get("status", "WAITING"))
    row.problem = None
    if status == "READY" and isinstance(out.get("licence"), str):
        row.status, row.licence = "READY", str(out["licence"])
    elif status in ("CANCELLED", "EXPIRED", "REVOKED"):
        row.status = status
        row.problem = {
            "CANCELLED": "Your Admin cancelled this invitation. Ask them for a new one.",
            "EXPIRED": "This invitation ended (7 days). Ask your Admin for a new one.",
            "REVOKED": "Your Admin revoked this licence. Ask them.",
        }[status]
    db.flush()
    return row


def _report(db: Session, now: datetime) -> dict[str, int]:
    return {
        "channels": int(db.scalar(select(func.count(Channel.id)).where(Channel.deleted_at.is_(None))) or 0),
        "projects": int(db.scalar(select(func.count(VideoProject.id))) or 0),
        "uploads_7d": int(
            db.scalar(select(func.count(UploadJob.id)).where(UploadJob.created_at >= now - timedelta(days=7)))
            or 0
        ),
    }


def checkin(
    db: Session, box: SecretBox, settings: Settings, now: datetime | None = None
) -> InstalledLicence | None:
    """Check in with the Admin's hub. Returns the installed row (or None without a hub licence)."""
    from tubeforge.main import app_version

    row = db.get(InstalledLicence, 1)
    if row is None or not row.hub:
        return row
    when = now or datetime.now(UTC)
    key, public = hub.pc_signer(db, box)
    body: dict[str, Any] = {
        "licence_id": str(row.licence_id), "pc": _pc(settings), "ts": hub.now_iso(when),
        "version": app_version(), "report": _report(db, when), "pc_key": hub.b64(public),
    }  # fmt: skip
    row.last_checkin_at = when
    try:
        out = _client(row.hub).post("checkin", hub.signed(key, body))
    except HubError as exc:
        row.checkin_problem = exc.message
        db.flush()
        return row
    if not hub.verify(row.admin_public_key, out) or out.get("echo") != body["ts"]:
        row.checkin_problem = "The answer was not signed by your Admin's key. Ask your Admin."
        db.flush()
        return row
    if out.get("licence_id") != str(row.licence_id):
        row.checkin_problem = "The hub answered about another licence."
    elif out.get("status") == "ACTIVE":
        row.last_ok_at, row.checkin_problem = when, None
    elif out.get("status") == "REVOKED":
        row.revoked_at = when
        row.checkin_problem = "Your Admin revoked this PC's licence."
    elif out.get("status") == "EXPIRED":
        row.checkin_problem = "Your licence has ended. Ask your Admin for a new one."
    else:
        row.checkin_problem = "Your Admin's PC does not know this licence. Ask your Admin."
    db.flush()
    return row


def periodic(db: Session, box: SecretBox, settings: Settings, now: datetime | None = None) -> dict[str, Any]:
    """team.hub (every 10 minutes): fetch a waiting licence; check in when one is due."""
    if settings.edition != "team":
        return {"skipped": "admin edition"}
    when = now or datetime.now(UTC)
    done: dict[str, Any] = {}
    joining = db.get(HubJoin, 1)
    if joining is not None and joining.status == "WAITING":
        done["join"] = (poll_join(db, box, when) or joining).status
    row = db.get(InstalledLicence, 1)
    if row is not None and row.hub and row.revoked_at is None:
        due = row.last_checkin_at is None or when - row.last_checkin_at >= hub.CHECKIN_EVERY
        failed = row.checkin_problem is not None and (
            row.last_checkin_at is None or when - row.last_checkin_at >= timedelta(minutes=30)
        )
        if due or failed:
            checked = checkin(db, box, settings, when)
            done["checkin"] = "ok" if checked and checked.checkin_problem is None else "problem"
    return done
