"""Invitations by e-mail (Phase 15T step T3, ADR-0055).

Admin PC, the Admin only, password re-entry first (Settings › Users and roles › Invitations):

- ``POST /invitations``: invite a person by name, Gmail, role and channels. TubeForge adds them as a
  team member (or uses the member already there) and makes a one-time invitation code, valid 7 days.
  Their earlier open invitations end.
- ``POST /invitations/{id}/show``: the code and the invitation e-mail, to read before sending.
- ``POST /invitations/{id}/send``: send that e-mail from the Admin's connected Gmail, only when the
  Admin presses Send (Notifications › Channels › E-mail; nothing is sent on its own).
- ``POST /invitations/accept``: paste the reply code the member's PC made. TubeForge signs that PC's
  licence (no PC code to type) and uses the invitation up.
- ``POST /invitations/{id}/cancel``.
- ``POST /licences/{id}/send``: e-mail a licence key to its person, again only on the Admin's press.

Member's PC (Team edition), before anyone signs in:

- ``POST /team/reply-code``: type the invitation code; get the reply code (the code plus this PC's
  code and name) to send back to the Admin.

Until step T4 links the PCs, the codes travel by e-mail or a message app.
"""

from __future__ import annotations

import platform
import secrets as pysecrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from tubeforge.api.deps import Db, Principal, client_ip, public, request_id, require, require_recent_reauth
from tubeforge.api.errors import ProblemError
from tubeforge.api.v1 import notify_settings
from tubeforge.api.v1.team import (
    EMAIL_RE,
    IssuedOut,
    admin_pc_only,
    current_brand,
    licence_token,
    sign_licence,
)
from tubeforge.api.v1.users import TeamRole
from tubeforge.audit import SYSTEM, record
from tubeforge.auth import passwords, scope
from tubeforge.auth.permissions import TEAM_ROLES
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    Channel,
    Invitation,
    Licence,
    Role,
    SystemSettings,
    User,
    UserChannel,
    UserRole,
)
from tubeforge.notify import gmail, rules
from tubeforge.notify.senders import SendError
from tubeforge.secrets import SecretBox, aad
from tubeforge.team import invite, machine
from tubeforge.team import pc as worker_pc

router = APIRouter(tags=["team"])
Manage = Annotated[Principal, Depends(require("settings.manage"))]
CODE_SEAL_PURPOSE = "team.invitation_code"
GUIDE_URL = (
    "https://github.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/blob/main/docs/TEAM_MEMBER_PC_GUIDE.md"
)
INSTALLER_URL = (
    "https://raw.githubusercontent.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/main/"
    "infra/windows/install-team-pc.ps1"
)


class InvitationOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    display_name: str
    role: str
    channels: list[str] = Field(description="Channel names given to them now.")
    code_hint: str = Field(description="The code's last 4 letters, to tell invitations apart.")
    licence_days: int | None
    created_at: datetime
    expires_at: datetime
    sent_at: datetime | None
    accepted_at: datetime | None
    pc_name: str | None
    pc_code: str | None = Field(description="The PC the licence was made for, once accepted.")
    licence_id: uuid.UUID | None
    status: str = Field(
        description="INVITED, REPLIED (waiting for your press), ACCEPTED, EXPIRED or CANCELLED"
    )
    reply_at: datetime | None = Field(default=None, description="T4: when their PC answered through the hub.")


class InvitationsOut(BaseModel):
    items: list[InvitationOut]
    sender: str | None = Field(description="The Gmail address invitations are sent from, if it works.")
    sender_problem: str | None = Field(description="Why nothing can be sent by e-mail yet.")


class InvitationIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=120)
    role: TeamRole
    channel_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    licence_days: int | None = Field(default=None, ge=1, le=3650, description="Empty: no end date.")


class EmailPreview(BaseModel):
    to: str
    subject: str
    text: str


class InvitationCodeOut(BaseModel):
    invitation: InvitationOut
    code: str
    email: EmailPreview


class SentOut(BaseModel):
    ok: bool
    message: str
    invitation: InvitationOut | None = None


class AcceptIn(BaseModel):
    reply: str = Field(min_length=10, max_length=4000)


class AcceptedOut(BaseModel):
    invitation: InvitationOut
    issued: IssuedOut
    email: EmailPreview


class ReplyIn(BaseModel):
    code: str = Field(min_length=10, max_length=60)


class ReplyOut(BaseModel):
    reply: str = Field(description="Send this to the Admin; it holds the invitation code and this PC.")
    pc_code: str
    pc_name: str


# ----------------------------------------------------------------------------------------- helpers
def _status(row: Invitation, now: datetime) -> str:
    if row.accepted_at:
        return "ACCEPTED"
    if row.cancelled_at:
        return "CANCELLED"
    if row.expires_at <= now:
        return "EXPIRED"
    return "REPLIED" if row.reply_at else "INVITED"


def _role_of(db: Db, user_id: uuid.UUID) -> str:
    names = set(
        db.scalars(
            select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)
        )
    )
    if "OWNER" in names:
        return "OWNER"
    return next((r for r in TEAM_ROLES if r in names), "NONE")


def _channel_names(db: Db, user_id: uuid.UUID) -> list[str]:
    return list(
        db.scalars(
            select(Channel.name)
            .join(UserChannel, UserChannel.channel_id == Channel.id)
            .where(UserChannel.user_id == user_id, Channel.deleted_at.is_(None))
            .order_by(Channel.name)
        )
    )


def _code(box: SecretBox, row: Invitation) -> str:
    return box.open(
        row.code_enc, key_id=row.key_id, purpose=CODE_SEAL_PURPOSE,
        associated=aad("invitations", "code_enc", str(row.id)),
    ).decode()  # fmt: skip


def _out(db: Db, row: Invitation, now: datetime | None = None) -> InvitationOut:
    when = now or datetime.now(UTC)
    user = db.get(User, row.user_id)
    assert user is not None
    licence = db.get(Licence, row.licence_id) if row.licence_id else None
    return InvitationOut(
        id=row.id, user_id=row.user_id, email=user.email, display_name=user.display_name,
        role=_role_of(db, user.id), channels=_channel_names(db, user.id),
        code_hint=row.code_hash[-4:].upper(), licence_days=row.licence_days, created_at=row.created_at,
        expires_at=row.expires_at, sent_at=row.sent_at, accepted_at=row.accepted_at, pc_name=row.pc_name,
        pc_code=machine.pretty(licence.machine_id) if licence
        else machine.pretty(row.reply_pc_code) if row.reply_pc_code else None,
        licence_id=row.licence_id, status=_status(row, when), reply_at=row.reply_at,
    )  # fmt: skip


def _brand(db: Db, request: Request) -> str:
    brand = current_brand(db, request)
    return brand.name if brand and brand.name else "TubeForge"


def _admin_name(p: Principal) -> str:
    return p.user.display_name or p.user.email


def invitation_email(
    db: Db, request: Request, p: Principal, row: Invitation, code: str
) -> EmailPreview:  # fmt: skip
    """The invitation e-mail, written for a person who has never seen TubeForge."""
    user = db.get(User, row.user_id)
    assert user is not None
    brand, role = _brand(db, request), _role_of(db, user.id).title()
    channels = ", ".join(_channel_names(db, user.id)) or "none yet (your Admin adds them later)"
    days = row.licence_days
    ends = f"{days} days after your PC is opened" if days else "no end date"
    system = db.get(SystemSettings, 1)
    hub_address = system.hub_address if system and system.hub_enabled else None
    steps = (
        f"""2. Install Tailscale (free) and sign in with the account {_admin_name(p)} shares with you:
     winget install --id Tailscale.Tailscale -e
3. Open http://127.0.0.1:8765. Under "I have an invitation code", type the code above, and as
   "Your Admin's hub address" type:

     {hub_address}

   then press "Send my reply". {_admin_name(p)} presses "Make their licence"; your PC fetches it
   by itself within a few minutes.
4. Choose your own password and sign in with {user.email}.
   (No Tailscale? Press "Make my reply code" instead and send the code to {_admin_name(p)}.)"""
        if hub_address
        else f"""2. Open http://127.0.0.1:8765. Under "I have an invitation code", type the code above and
   press "Make my reply code".
3. Copy the reply code (it starts with TFR1.) and send it back to {_admin_name(p)} by reply to this
   e-mail or by message.
4. {_admin_name(p)} sends you your licence. Paste it into "Paste the licence", choose your own
   password, and sign in with {user.email}."""
    )
    text = f"""Hello {user.display_name},

{_admin_name(p)} invites you to work with {brand} on your own PC.

  Your role:      {role}
  Your channels:  {channels}
  Your licence:   {ends}

YOUR INVITATION CODE (valid until {row.expires_at:%d %b %Y}, use it once):

    {code}

WHAT TO DO
1. Install {brand} as a team member PC (about 45-60 minutes, everything is free).
   Press the Windows key, type PowerShell, press Enter, then paste these one at a time:

     cd $env:USERPROFILE\\Downloads
     curl.exe -L -o install-team-pc.ps1 {INSTALLER_URL}
     powershell -ExecutionPolicy Bypass -File .\\install-team-pc.ps1

   The full guide: {GUIDE_URL}
{steps}

Never send your password to anyone. This code opens nothing on its own: only your Admin can turn
it into a licence, and only for your PC.
"""
    return EmailPreview(to=user.email, subject=f"[{brand}] Your invitation to work with {brand}", text=text)


def licence_email(db: Db, request: Request, p: Principal, user: User, token: str) -> EmailPreview:
    brand = _brand(db, request)
    text = f"""Hello {user.display_name},

Here is your {brand} licence for your PC. It works only on that PC.

1. Open http://127.0.0.1:8765 on your PC.
2. Paste all of the licence below into "Paste the licence".
3. Choose your own password (at least 12 characters), press "Open this PC", then sign in with
   {user.email}.

YOUR LICENCE (copy everything from TFL1. to the end):

{token}

{_admin_name(p)}
"""
    return EmailPreview(to=user.email, subject=f"[{brand}] Your licence for your PC", text=text)


def _sender_state(db: Db, p: Principal) -> tuple[str | None, str | None]:
    account = gmail.ready_sender(db, p.user.id)
    if account is not None:
        return account.email, None
    if gmail.sender(db, p.user.id) is None:
        return None, (
            "No Gmail is connected for sending. Connect one in Notification Center › Channels › "
            "E-mail (and press Send a test), or copy the e-mail and send it yourself."
        )
    return None, (
        "The Gmail for sending needs a working test first: Notification Center › Channels › E-mail › "
        "Send a test (or Reconnect). Or copy the e-mail and send it yourself."
    )


def _send(db: Db, request: Request, p: Principal, mail: EmailPreview) -> tuple[bool, str]:
    """Send one e-mail from the Admin's Gmail sender to another person, on the Admin's press."""
    account = gmail.ready_sender(db, p.user.id)
    if account is None:
        return False, _sender_state(db, p)[1] or "Gmail is not ready."
    tg, closer, senders = notify_settings.SENDERS()
    try:
        if senders.gmail is None:
            return False, "Gmail sending is not available."
        cfg = {**gmail.config(db, request.app.state.secret_box, account), "to_addr": mail.to}
        senders.gmail.send(cfg, mail.subject, mail.text)
    except SendError as exc:
        return False, rules.clean(exc.message)
    finally:
        tg.close()
        closer.close()
    return True, f"Sent from {account.email} to {mail.to}."


def _find(db: Db, invitation_id: uuid.UUID) -> Invitation:
    row = db.get(Invitation, invitation_id)
    if row is None:
        raise ProblemError(404, "NOT_FOUND", "Not found", "There is no such invitation.")
    return row


def _audit(request: Request, db: Db, p: Principal, action: str, row: Invitation, **details: object) -> None:
    record(
        db, actor=p.actor, action=action, entity_type="invitation", entity_id=str(row.id),
        details=details, ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip


def _member(db: Db, request: Request, p: Principal, body: InvitationIn) -> User:
    """The team member to invite: added now, or the one already here (role and channels updated)."""
    email = body.email.strip()
    if not EMAIL_RE.match(email):
        raise ProblemError(422, "EMAIL_INVALID", "E-mail address", "That e-mail address does not look valid.")
    wanted = list(dict.fromkeys(body.channel_ids))
    found = set(db.scalars(select(Channel.id).where(Channel.id.in_(wanted), Channel.deleted_at.is_(None))))
    if missing := [str(i) for i in wanted if i not in found]:
        raise ProblemError(422, "CHANNEL_NOT_FOUND", "Unknown channel", f"No such channel: {missing[0]}.")
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and user.deleted_at is not None:
        raise ProblemError(
            409, "USER_REMOVED", "Removed user", "That person was removed. Use another e-mail address."
        )
    if user is not None and _role_of(db, user.id) == "OWNER":
        raise ProblemError(
            409, "ADMIN_USER", "The Admin", "The Admin is not invited (they have every right)."
        )
    if user is None:
        # They never sign in on this PC: a random password nobody knows. On their own PC they choose one.
        user = User(
            id=uuid7(), email=email, display_name=body.display_name.strip(),
            password_hash=passwords.hash_password(pysecrets.token_urlsafe(32)),
        )  # fmt: skip
        db.add(user)
        db.flush()
        action = "user.added"
    else:
        user.display_name = body.display_name.strip()
        action = "user.changed"
    role = db.scalar(select(Role).where(Role.name == body.role))
    if role is None:
        raise ProblemError(503, "NOT_READY", "Not ready", "Roles are missing: run 'tubeforge-db upgrade'.")
    db.query(UserRole).filter(UserRole.user_id == user.id).delete()
    db.add(UserRole(user_id=user.id, role_id=role.id, channel_id=None))
    db.query(UserChannel).filter(UserChannel.user_id == user.id).delete()
    db.flush()
    for cid in wanted:
        scope.grant(db, user.id, cid, by=p.user.id)
    record(
        db, actor=p.actor, action=action, entity_type="user", entity_id=str(user.id),
        details={"email": user.email, "role": body.role, "channels": [str(i) for i in wanted],
                 "via": "invite"},
        ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    return user


# ------------------------------------------------------------------------------- the Admin's side
@router.get("/invitations", response_model=InvitationsOut)
def list_invitations(request: Request, db: Db, p: Manage) -> InvitationsOut:
    admin_pc_only(request)
    now = datetime.now(UTC)
    rows = db.scalars(select(Invitation).order_by(Invitation.created_at.desc()).limit(100))
    sender, problem = _sender_state(db, p)
    return InvitationsOut(items=[_out(db, r, now) for r in rows], sender=sender, sender_problem=problem)


@router.post("/invitations", response_model=InvitationCodeOut, status_code=201)
def create_invitation(body: InvitationIn, request: Request, db: Db, p: Manage) -> InvitationCodeOut:
    """Invite a person (password re-entry first). Nothing is sent until the Admin presses Send."""
    admin_pc_only(request)
    require_recent_reauth(p)
    user = _member(db, request, p, body)
    now = datetime.now(UTC)
    db.execute(  # one open invitation per person
        update(Invitation)
        .where(
            Invitation.user_id == user.id, Invitation.accepted_at.is_(None), Invitation.cancelled_at.is_(None)
        )
        .values(cancelled_at=now, cancelled_by=p.user.id)
    )
    code = invite.new_code()
    row = Invitation(
        id=uuid7(), user_id=user.id, code_hash=invite.code_hash(code), code_enc=b"", key_id="",
        licence_days=body.licence_days, created_by=p.user.id, created_at=now,
        expires_at=now + timedelta(days=invite.VALID_DAYS),
    )  # fmt: skip
    box: SecretBox = request.app.state.secret_box
    sealed = box.seal(
        code.encode(), purpose=CODE_SEAL_PURPOSE, associated=aad("invitations", "code_enc", str(row.id))
    )
    row.code_enc, row.key_id = sealed.ciphertext, sealed.key_id
    db.add(row)
    db.flush()
    _audit(request, db, p, "invitation.created", row, email=user.email, role=body.role,
           licence_days=body.licence_days)  # fmt: skip
    out = InvitationCodeOut(
        invitation=_out(db, row, now), code=code, email=invitation_email(db, request, p, row, code)
    )
    db.commit()
    return out


def _open(db: Db, row: Invitation, now: datetime) -> None:
    status = _status(row, now)
    if status in ("INVITED", "REPLIED"):
        return
    messages = {
        "ACCEPTED": "This invitation was already used. Make a new one for another PC.",
        "CANCELLED": "This invitation was cancelled (a newer one replaced it, or the Admin cancelled it).",
        "EXPIRED": "This invitation has ended (7 days). Make a new one.",
    }
    raise ProblemError(409, f"INVITATION_{status}", "Invitation not open", messages[status])


@router.post("/invitations/{invitation_id}/show", response_model=InvitationCodeOut)
def show_invitation(invitation_id: uuid.UUID, request: Request, db: Db, p: Manage) -> InvitationCodeOut:
    """The code and the e-mail again, to read before sending (password re-entry first; logged)."""
    admin_pc_only(request)
    require_recent_reauth(p)
    row = _find(db, invitation_id)
    _open(db, row, datetime.now(UTC))
    code = _code(request.app.state.secret_box, row)
    _audit(request, db, p, "invitation.code_shown", row)
    out = InvitationCodeOut(
        invitation=_out(db, row), code=code, email=invitation_email(db, request, p, row, code)
    )
    db.commit()
    return out


@router.post("/invitations/{invitation_id}/send", response_model=SentOut)
def send_invitation(invitation_id: uuid.UUID, request: Request, db: Db, p: Manage) -> SentOut:
    """Send the invitation e-mail from the Admin's Gmail: only when the Admin presses Send."""
    admin_pc_only(request)
    require_recent_reauth(p)
    row = _find(db, invitation_id)
    now = datetime.now(UTC)
    _open(db, row, now)
    mail = invitation_email(db, request, p, row, _code(request.app.state.secret_box, row))
    ok, message = _send(db, request, p, mail)
    if ok:
        row.sent_at = now
    _audit(request, db, p, "invitation.sent" if ok else "invitation.send_failed", row, to=mail.to,
           problem=None if ok else message)  # fmt: skip
    out = SentOut(ok=ok, message=message, invitation=_out(db, row, now))
    db.commit()
    return out


@router.post("/invitations/{invitation_id}/cancel", response_model=InvitationOut)
def cancel_invitation(invitation_id: uuid.UUID, request: Request, db: Db, p: Manage) -> InvitationOut:
    admin_pc_only(request)
    require_recent_reauth(p)
    row = _find(db, invitation_id)
    now = datetime.now(UTC)
    if row.accepted_at is None and row.cancelled_at is None:
        row.cancelled_at, row.cancelled_by = now, p.user.id
        _audit(request, db, p, "invitation.cancelled", row)
    out = _out(db, row, now)
    db.commit()
    return out


@router.post("/invitations/accept", response_model=AcceptedOut)
def accept_reply(body: AcceptIn, request: Request, db: Db, p: Manage) -> AcceptedOut:
    """Paste the member's reply code: their PC's licence is signed and the invitation is used up."""
    admin_pc_only(request)
    require_recent_reauth(p)
    try:
        reply = invite.read_reply(body.reply)
    except invite.InviteError as exc:
        raise ProblemError(422, exc.code, "Reply code", exc.message) from exc
    row = db.scalar(select(Invitation).where(Invitation.code_hash == invite.code_hash(reply.code)))
    if row is None:
        raise ProblemError(
            404, "INVITATION_UNKNOWN", "Unknown invitation",
            "No invitation on this PC has that code. Was it made on another Admin PC?",
        )  # fmt: skip
    if row.reply_pc_code and machine.normalise(row.reply_pc_code) != machine.normalise(reply.pc_code):
        raise ProblemError(
            409, "REPLY_OTHER_PC", "Another PC answered",
            "A different PC already answered this invitation through the hub. Cancel it and make a new one.",
        )  # fmt: skip
    out = _make(db, request, p, row, reply.pc_code, reply.pc_name or None, row.reply_pc_key, "invitation")
    db.commit()
    return out


def _make(
    db: Db, request: Request, p: Principal, row: Invitation, pc_code: str, pc_name: str | None,
    pc_key: bytes | None, via: str,
) -> AcceptedOut:  # fmt: skip
    now = datetime.now(UTC)
    _open(db, row, now)
    user = db.get(User, row.user_id)
    if user is None or user.deleted_at is not None:
        raise ProblemError(409, "USER_REMOVED", "Removed user", "That person was removed from this PC.")
    role = _role_of(db, user.id)
    if role not in TEAM_ROLES:
        raise ProblemError(409, "NOT_A_TEAM_MEMBER", "No team role", "Give them a team role first.")
    issued = sign_licence(db, request, p, user, role, pc_code, row.licence_days, via=via, pc_key=pc_key)
    row.accepted_at, row.licence_id, row.pc_name = now, issued.licence.id, pc_name or row.pc_name
    db.flush()
    _audit(request, db, p, "invitation.accepted", row, email=user.email,
           pc=machine.pretty(pc_code), pc_name=pc_name, via=via)  # fmt: skip
    return AcceptedOut(
        invitation=_out(db, row, now), issued=issued, email=licence_email(db, request, p, user, issued.token)
    )


@router.post("/invitations/{invitation_id}/approve", response_model=AcceptedOut)
def approve_reply(invitation_id: uuid.UUID, request: Request, db: Db, p: Manage) -> AcceptedOut:
    """Make their licence: the reply came through the hub; their PC fetches the licence itself."""
    admin_pc_only(request)
    require_recent_reauth(p)
    row = _find(db, invitation_id)
    if row.reply_pc_code is None or row.reply_at is None:
        raise ProblemError(409, "NO_REPLY", "No answer yet", "Their PC has not answered through the hub yet.")
    out = _make(db, request, p, row, row.reply_pc_code, row.pc_name, row.reply_pc_key, "hub")
    db.commit()
    return out


@router.post("/licences/{licence_id}/send", response_model=SentOut)
def send_licence(licence_id: uuid.UUID, request: Request, db: Db, p: Manage) -> SentOut:
    """E-mail a saved licence key to its person, from the Admin's Gmail, on the Admin's press."""
    admin_pc_only(request)
    require_recent_reauth(p)
    row = db.get(Licence, licence_id)
    if row is None:
        raise ProblemError(404, "NOT_FOUND", "Not found", "There is no such licence.")
    if row.revoked_at is not None:
        raise ProblemError(409, "LICENCE_REVOKED", "Revoked", "This licence was revoked; it is not sent.")
    if row.token_enc is None or row.key_id is None:
        raise ProblemError(
            409, "KEY_NOT_SAVED", "Key not saved",
            "This licence was made before keys were saved. Make a new licence for this PC.",
        )  # fmt: skip
    user = db.get(User, row.user_id)
    assert user is not None
    mail = licence_email(db, request, p, user, licence_token(request, row))
    ok, message = _send(db, request, p, mail)
    record(
        db, actor=p.actor, action="licence.sent" if ok else "licence.send_failed", entity_type="licence",
        entity_id=str(row.id), details={"to": mail.to, "problem": None if ok else message},
        ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    db.commit()
    return SentOut(ok=ok, message=message)


# --------------------------------------------------------------------------- the member's PC side
@router.post("/team/reply-code", response_model=ReplyOut, dependencies=[Depends(public)])
def reply_code(body: ReplyIn, request: Request, db: Db) -> ReplyOut:
    """On a team member PC: turn the invitation code into the reply code for the Admin."""
    settings = request.app.state.settings
    if settings.edition != "team":
        raise ProblemError(
            409, "ADMIN_EDITION", "Team member PCs only",
            "This is an Admin PC. Invitation codes are typed on the team member's own PC.",
        )  # fmt: skip
    code, problem = worker_pc.pc_code(settings)
    if code is None:
        raise ProblemError(503, "PC_CODE_UNKNOWN", "PC code", problem or "This PC's code could not be read.")
    name = platform.node() or "PC"
    try:
        reply = invite.make_reply(body.code, code, name)
    except invite.InviteError as exc:
        raise ProblemError(422, exc.code, "Invitation code", exc.message) from exc
    record(
        db, actor=SYSTEM, action="team.reply_code_made", entity_type="invitation", entity_id="-",
        details={"code_hint": invite.code_hash(body.code)[-4:].upper()},
        ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    db.commit()
    return ReplyOut(reply=reply, pc_code=machine.pretty(code), pc_name=invite.read_reply(reply).pc_name)
