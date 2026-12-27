"""PC licences (Phase 15T step T2, ADR-0055).

Worker PC (Team edition), reachable before anyone signs in:

- ``GET /team/status``: is this PC open, its PC code, and whose licence it holds.
- ``POST /team/activate``: paste the licence the Admin sent (and choose a password the first time).

Admin PC (Admin edition), the Admin only, password re-entry first:

- ``POST /users/{id}/licences``: sign a licence for that person on one PC (by its PC code). Their
  earlier licences are revoked: one person, one PC.
- ``POST /licences/{id}/revoke``: revoke a licence. The worker PC locks at its next check-in with
  the Admin's hub (step T4); until then the licence's end date is what stops it.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from tubeforge.api.deps import Db, Principal, client_ip, public, request_id, require, require_recent_reauth
from tubeforge.api.errors import ProblemError
from tubeforge.audit import SYSTEM, record
from tubeforge.auth.permissions import TEAM_ROLES
from tubeforge.db.ids import uuid7
from tubeforge.db.models import Channel, InstalledLicence, Licence, Role, User, UserChannel, UserRole
from tubeforge.secrets import SecretBox, aad
from tubeforge.team import licence as lic
from tubeforge.team import machine
from tubeforge.team import pc as worker_pc

router = APIRouter(tags=["team"])
Manage = Annotated[Principal, Depends(require("settings.manage"))]


class LicenceSummary(BaseModel):
    email: str
    display_name: str
    role: str
    channels: list[dict[str, str]]
    expires_at: datetime | None
    admin_key: str = Field(description="The Admin key's fingerprint; the owner compares it with theirs.")


class TeamStatusOut(BaseModel):
    edition: str = Field(description="admin = the owner's PC; team = a worker PC.")
    licensed: bool
    pc_code: str | None = Field(description="This PC's code (Team edition), to send to the Admin.")
    code: str | None = Field(description="Why the PC is locked, e.g. LICENCE_REQUIRED, LICENCE_OTHER_PC.")
    message: str | None
    licence: LicenceSummary | None
    has_account: bool = Field(description="A renewal keeps the password; the first activation sets one.")


class ActivateIn(BaseModel):
    licence: str = Field(min_length=10, max_length=20000)
    password: str | None = Field(default=None, max_length=200)


class LicenceOut(BaseModel):
    id: uuid.UUID
    pc_code: str
    role: str
    channels: list[dict[str, str]]
    issued_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None
    status: str = Field(description="ACTIVE, EXPIRED or REVOKED")
    saved: bool = Field(default=False, description="The full key is saved here and can be shown again.")


class IssuedOut(BaseModel):
    licence: LicenceOut
    token: str = Field(
        description="The licence text: send it to the person (or save it as a .tflicence file)."
    )
    file_name: str


class LicenceIn(BaseModel):
    pc_code: str = Field(min_length=20, max_length=40)
    days: int | None = Field(default=None, ge=1, le=3650, description="Empty: no end date.")


def _status(db: Db, request: Request) -> TeamStatusOut:
    found = worker_pc.state(db, request.app.state.settings)
    summary = (
        LicenceSummary(
            email=found.licence.email, display_name=found.licence.display_name, role=found.licence.role,
            channels=found.licence.channels, expires_at=found.licence.expires_at,
            admin_key=found.licence.admin_fingerprint,
        )
        if found.licence
        else None
    )  # fmt: skip
    has_account = db.get(InstalledLicence, 1) is not None
    return TeamStatusOut(
        edition=found.edition, licensed=found.licensed, pc_code=found.pc_code, code=found.code,
        message=found.message, licence=summary, has_account=has_account,
    )  # fmt: skip


@router.get("/team/status", response_model=TeamStatusOut, dependencies=[Depends(public)])
def team_status(request: Request, db: Db) -> TeamStatusOut:
    return _status(db, request)


@router.post("/team/activate", response_model=TeamStatusOut, dependencies=[Depends(public)])
def activate(body: ActivateIn, request: Request, db: Db) -> TeamStatusOut:
    """Install a licence on this worker PC. It must name this PC and come from this PC's Admin."""
    try:
        found, made = worker_pc.activate(db, request.app.state.settings, body.licence, body.password)
    except lic.LicenceError as exc:
        status = 422 if exc.code in ("PASSWORD_NEEDED", "PASSWORD_WEAK", "LICENCE_INVALID") else 409
        raise ProblemError(status, exc.code, "The licence did not open this PC", exc.message) from exc
    assert found.licence is not None
    record(
        db, actor=SYSTEM, action="team.activated", entity_type="licence",
        entity_id=str(found.licence.licence_id),
        details={"email": found.licence.email, "role": found.licence.role, "new_account": made},
        ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    db.commit()
    return _status(db, request)


# ------------------------------------------------------------------------------ the Admin's side
def admin_pc_only(request: Request) -> None:
    if request.app.state.settings.edition != "admin":
        raise ProblemError(
            409, "TEAM_EDITION", "Admin PC only", "Users and licences are managed on the Admin's PC."
        )


def licence_out(row: Licence, now: datetime | None = None) -> LicenceOut:
    when = now or datetime.now(UTC)
    status = (
        "REVOKED" if row.revoked_at else "EXPIRED" if row.expires_at and row.expires_at <= when else "ACTIVE"
    )
    return LicenceOut(
        id=row.id, pc_code=machine.pretty(row.machine_id), role=row.role, channels=row.channels,
        issued_at=row.issued_at, expires_at=row.expires_at, revoked_at=row.revoked_at, status=status,
        saved=row.token_enc is not None,
    )  # fmt: skip


LICENCE_SEAL_PURPOSE = "team.licence_token"


def _file_name(email: str) -> str:
    return f"{email.split('@')[0]}.tflicence"


def _member_role(db: Db, user_id: uuid.UUID) -> str | None:
    names = set(
        db.scalars(
            select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)
        )
    )
    return next((r for r in TEAM_ROLES if r in names), None)


@router.post("/users/{user_id}/licences", response_model=IssuedOut, status_code=201)
def issue_licence(user_id: uuid.UUID, body: LicenceIn, request: Request, db: Db, p: Manage) -> IssuedOut:
    """Sign a licence for this person on one PC (password re-entry first)."""
    admin_pc_only(request)
    require_recent_reauth(p)
    user = db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise ProblemError(404, "NOT_FOUND", "Not found", "There is no such user.")
    role = _member_role(db, user.id)
    if role is None:
        raise ProblemError(
            409, "NOT_A_TEAM_MEMBER", "No team role", "Licences are for Editors, Authors and Subscribers."
        )
    if not machine.is_code(body.pc_code):
        raise ProblemError(
            422,
            "PC_CODE_INVALID",
            "PC code",
            "A PC code has 20 letters and digits, like ABCDE-FGHIJ-KLMNO-PQRST.",
        )
    now = datetime.now(UTC)
    channels = [
        {"id": str(c.id), "name": c.name}
        for c in db.scalars(
            select(Channel)
            .join(UserChannel, UserChannel.channel_id == Channel.id)
            .where(UserChannel.user_id == user.id, Channel.deleted_at.is_(None))
            .order_by(Channel.name)
        )
    ]
    db.execute(  # one person, one PC: a new licence replaces the earlier ones
        update(Licence)
        .where(Licence.user_id == user.id, Licence.revoked_at.is_(None))
        .values(revoked_at=now, revoked_by=p.user.id)
    )
    row = Licence(
        id=uuid7(), user_id=user.id, machine_id=machine.normalise(body.pc_code), role=role, channels=channels,
        issued_by=p.user.id, issued_at=now, expires_at=now + timedelta(days=body.days) if body.days else None,
    )  # fmt: skip
    db.add(row)
    db.flush()
    token = lic.sign(
        db, request.app.state.secret_box, licence_id=row.id, email=user.email, display_name=user.display_name,
        role=role, channels=channels, machine_id=row.machine_id, issued_at=now, expires_at=row.expires_at,
    )  # fmt: skip
    secrets: SecretBox = request.app.state.secret_box
    sealed = secrets.seal(
        token.encode(), purpose=LICENCE_SEAL_PURPOSE, associated=aad("licences", "token_enc", str(row.id))
    )
    row.token_enc, row.key_id = sealed.ciphertext, sealed.key_id
    record(
        db, actor=p.actor, action="licence.issued", entity_type="licence", entity_id=str(row.id),
        details={"email": user.email, "role": role, "pc": machine.pretty(row.machine_id), "days": body.days},
        ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    out = IssuedOut(licence=licence_out(row, now), token=token, file_name=_file_name(user.email))
    db.commit()
    return out


@router.post("/licences/{licence_id}/key", response_model=IssuedOut)
def show_licence_key(licence_id: uuid.UUID, request: Request, db: Db, p: Manage) -> IssuedOut:
    """Show a saved licence key again (password re-entry first; recorded in the audit log)."""
    admin_pc_only(request)
    require_recent_reauth(p)
    row = db.get(Licence, licence_id)
    if row is None:
        raise ProblemError(404, "NOT_FOUND", "Not found", "There is no such licence.")
    if row.token_enc is None or row.key_id is None:
        raise ProblemError(
            409, "KEY_NOT_SAVED", "Key not saved",
            "This licence was made before keys were saved. Make a new licence for this PC.",
        )  # fmt: skip
    box: SecretBox = request.app.state.secret_box
    token = box.open(
        row.token_enc, key_id=row.key_id, purpose=LICENCE_SEAL_PURPOSE,
        associated=aad("licences", "token_enc", str(row.id)),
    ).decode()  # fmt: skip
    user = db.get(User, row.user_id)
    record(
        db, actor=p.actor, action="licence.key_shown", entity_type="licence", entity_id=str(row.id),
        details={"pc": machine.pretty(row.machine_id)},
        ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    out = IssuedOut(
        licence=licence_out(row), token=token, file_name=_file_name(user.email if user else "licence")
    )
    db.commit()
    return out


@router.post("/licences/{licence_id}/revoke", response_model=LicenceOut)
def revoke_licence(licence_id: uuid.UUID, request: Request, db: Db, p: Manage) -> LicenceOut:
    """Revoke a licence (password re-entry first). The worker PC locks at its next check-in (T4)."""
    admin_pc_only(request)
    require_recent_reauth(p)
    row = db.get(Licence, licence_id)
    if row is None:
        raise ProblemError(404, "NOT_FOUND", "Not found", "There is no such licence.")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        row.revoked_by = p.user.id
        record(
            db, actor=p.actor, action="licence.revoked", entity_type="licence", entity_id=str(row.id),
            details={"pc": machine.pretty(row.machine_id)},
            ip=client_ip(request), request_id=request_id(request),
        )  # fmt: skip
    out = licence_out(row)
    db.commit()
    return out
