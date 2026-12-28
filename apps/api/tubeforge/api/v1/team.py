"""PC licences (Phase 15T step T2, ADR-0055).

Worker PC (Team edition), reachable before anyone signs in:

- ``GET /team/status``: is this PC open, its PC code, and whose licence it holds.
- ``POST /team/activate``: paste the licence the Admin sent (and choose a password the first time).

Admin PC (Admin edition), the Admin only, password re-entry first:

- ``POST /users/{id}/licences``: sign a licence for that person on one PC (by its PC code). Their
  earlier licences are revoked: one person, one PC.
- ``POST /licences/{id}/revoke``: revoke a licence. The worker PC locks at its next check-in with
  the Admin's hub (step T4); until then the licence's end date is what stops it.

New Admin PCs (C3: a white-label customer or the owner's second business; owner decision D-18):

- ``POST /team/admin-activate`` (before sign-in): paste the owner's Admin licence into a locked
  Admin-edition PC; the first time it also makes that Admin's account.
- ``GET/POST /admin-licences``, ``POST /admin-licences/{id}/key|revoke``: Settings › Admin licences,
  on the owner's PC only. A C3 cannot make Admin licences (D-18 c). Every Admin licence ends (D-18 b).
- ``GET /brand``, ``GET /brand/logo`` (before sign-in) and ``PUT /brand``, ``PUT|DELETE /brand/logo``:
  the name and logo shown instead of "TubeForge" (D-18 a). A team member PC shows its Admin's.
"""

from __future__ import annotations

import base64
import binascii
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from tubeforge.api.deps import Db, Principal, client_ip, public, request_id, require, require_recent_reauth
from tubeforge.api.errors import ProblemError
from tubeforge.audit import SYSTEM, record
from tubeforge.auth.permissions import TEAM_ROLES
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AdminLicence,
    Channel,
    HubJoin,
    InstalledLicence,
    Licence,
    Role,
    SystemSettings,
    User,
    UserChannel,
    UserRole,
)
from tubeforge.secrets import SecretBox, aad
from tubeforge.team import admin_licence as alic
from tubeforge.team import hub_member, machine
from tubeforge.team import licence as lic
from tubeforge.team import pc as worker_pc
from tubeforge.team.hub import HubError

router = APIRouter(tags=["team"])
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
Manage = Annotated[Principal, Depends(require("settings.manage"))]


class LicenceSummary(BaseModel):
    email: str
    display_name: str
    role: str
    channels: list[dict[str, str]]
    expires_at: datetime | None
    admin_key: str = Field(description="The Admin key's fingerprint; the owner compares it with theirs.")


class AdminLicenceSummary(BaseModel):
    email: str
    display_name: str
    expires_at: datetime
    owner_key: str = Field(description="The owner's Admin key that signed it.")


class TeamStatusOut(BaseModel):
    edition: str = Field(description="admin = the owner's PC; team = a worker PC.")
    licensed: bool
    pc_code: str | None = Field(description="This PC's code (Team edition), to send to the Admin.")
    code: str | None = Field(description="Why the PC is locked, e.g. LICENCE_REQUIRED, LICENCE_OTHER_PC.")
    message: str | None
    licence: LicenceSummary | None
    has_account: bool = Field(description="A renewal keeps the password; the first activation sets one.")
    admin_licence: AdminLicenceSummary | None = Field(
        default=None, description="A new Admin PC (C3): the owner's Admin licence that opens it."
    )
    hub: HubLinkOut | None = Field(default=None, description="T4: this team PC's link to the Admin's hub.")


class HubJoinOut(BaseModel):
    hub: str
    status: str = Field(description="WAITING, READY, CANCELLED, EXPIRED or REVOKED")
    sent_at: datetime
    last_poll_at: datetime | None
    problem: str | None
    licence: str | None = Field(description="READY: the licence, to install with a password.")


class HubLinkOut(BaseModel):
    address: str | None = Field(description="The hub the licence names (none: a licence made by hand).")
    last_checkin_at: datetime | None
    last_ok_at: datetime | None
    problem: str | None
    locks_at: datetime | None = Field(description="Without a good check-in, the PC locks at this time.")
    join: HubJoinOut | None


class ActivateIn(BaseModel):
    licence: str = Field(min_length=10, max_length=200_000)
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
    last_seen_at: datetime | None = Field(
        default=None, description="T4: the PC's last check-in with the hub."
    )
    last_version: str | None = None
    last_report: dict[str, Any] | None = Field(
        default=None,
        description="Counts only: channels, projects, uploads_7d, videos_made/approved/published and "
        "(T5) per_channel {YouTube channel id: {made, approved, published}}.",
    )


class IssuedOut(BaseModel):
    licence: LicenceOut
    token: str = Field(
        description="The licence text: send it to the person (or save it as a .tflicence file)."
    )
    file_name: str


class LicenceIn(BaseModel):
    pc_code: str = Field(min_length=20, max_length=40)
    days: int | None = Field(default=None, ge=1, le=3650, description="Empty: no end date.")


TeamStatusOut.model_rebuild()


def _hub_link(db: Db) -> HubLinkOut | None:
    from tubeforge.team.hub import OFFLINE_LOCK

    row, joining = db.get(InstalledLicence, 1), db.get(HubJoin, 1)
    if (row is None or not row.hub) and joining is None:
        return None
    join = (
        HubJoinOut(
            hub=joining.hub, status=joining.status, sent_at=joining.sent_at,
            last_poll_at=joining.last_poll_at,
            problem=joining.problem, licence=joining.licence if joining.status == "READY" else None,
        )
        if joining
        else None
    )  # fmt: skip
    if row is None or not row.hub:
        return HubLinkOut(
            address=None, last_checkin_at=None, last_ok_at=None, problem=None, locks_at=None, join=join
        )
    last = max(row.last_ok_at or row.installed_at, row.installed_at)
    return HubLinkOut(
        address=row.hub, last_checkin_at=row.last_checkin_at, last_ok_at=row.last_ok_at,
        problem=row.checkin_problem, locks_at=None if row.revoked_at else last + OFFLINE_LOCK, join=join,
    )  # fmt: skip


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
    if found.edition == "team":
        has_account = db.get(InstalledLicence, 1) is not None
    else:
        has_account = db.scalar(
            select(User.id).join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(Role.name == "OWNER", User.deleted_at.is_(None)).limit(1)
        ) is not None  # fmt: skip
    admin = (
        AdminLicenceSummary(
            email=found.admin_licence.email, display_name=found.admin_licence.display_name,
            expires_at=found.admin_licence.expires_at, owner_key=found.admin_licence.owner_fingerprint,
        )
        if found.admin_licence
        else None
    )  # fmt: skip
    return TeamStatusOut(
        edition=found.edition, licensed=found.licensed, pc_code=found.pc_code, code=found.code,
        message=found.message, licence=summary, has_account=has_account, admin_licence=admin,
        hub=_hub_link(db) if found.edition == "team" else None,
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
    joining = db.get(HubJoin, 1)
    if joining is not None:  # the licence from the hub is installed: the waiting step is over
        db.delete(joining)
    db.commit()
    if found.licence.hub:  # tell the Admin's hub at once (a failure here is retried by the 10-minute job)
        hub_member.checkin(db, request.app.state.secret_box, request.app.state.settings)
        db.commit()
    return _status(db, request)


# ------------------------------------------------------------------- a team PC and the Admin's hub
class HubJoinIn(BaseModel):
    code: str = Field(min_length=16, max_length=40, description="The invitation code from the e-mail.")
    hub: str = Field(min_length=7, max_length=200, description="The Admin PC's Tailscale address.")


def _team_pc_only(request: Request) -> None:
    if request.app.state.settings.edition != "team":
        raise ProblemError(409, "ADMIN_EDITION", "Team member PCs only", "This is an Admin PC.")


def _hub_problem(exc: Exception) -> ProblemError:
    from tubeforge.team.invite import InviteError

    if isinstance(exc, InviteError):
        return ProblemError(422, exc.code, "Check the invitation code", exc.message)
    assert isinstance(exc, HubError)
    status = 422 if exc.code in ("HUB_ADDRESS_INVALID", "HUB_NOT_TAILSCALE") else 502
    return ProblemError(status, exc.code, "The Admin's hub did not take it", exc.message)


@router.post("/team/hub-join", response_model=TeamStatusOut, dependencies=[Depends(public)])
def hub_join(body: HubJoinIn, request: Request, db: Db) -> TeamStatusOut:
    """Send this PC's reply to the Admin's hub; the licence comes back once the Admin presses Make."""
    from tubeforge.team.invite import InviteError

    _team_pc_only(request)
    try:
        hub_member.join(db, request.app.state.secret_box, request.app.state.settings, body.code, body.hub)
    except (InviteError, HubError) as exc:
        db.rollback()
        raise _hub_problem(exc) from exc
    db.commit()
    return _status(db, request)


@router.post("/team/hub-check", response_model=TeamStatusOut, dependencies=[Depends(public)])
def hub_check(request: Request, db: Db) -> TeamStatusOut:
    """Check now: ask the hub for a waiting licence, and check in (a PC locked for 7 days opens again)."""
    _team_pc_only(request)
    box, settings = request.app.state.secret_box, request.app.state.settings
    hub_member.poll_join(db, box)
    hub_member.checkin(db, box, settings)
    db.commit()
    return _status(db, request)


class HubSettingsOut(BaseModel):
    enabled: bool
    address: str | None = Field(description="The address team PCs use (this PC's Tailscale address).")
    detected: str | None = Field(description="This PC's Tailscale address right now (tailscale ip -4).")
    port: int
    message: str


class HubSettingsIn(BaseModel):
    enabled: bool
    address: str | None = Field(
        default=None, max_length=200, description="Empty: the detected Tailscale address."
    )


def _hub_settings(db: Db, request: Request) -> HubSettingsOut:
    from tubeforge import cli
    from tubeforge.team import hub

    system = _system(db)
    detected = request.app.state.tailscale_ip()
    _ip, message = cli.hub_bind_address(system.hub_enabled, system.hub_address, detected)
    return HubSettingsOut(
        enabled=system.hub_enabled,
        address=system.hub_address,
        detected=detected,
        port=hub.PORT,
        message=message,
    )


@router.get("/team/hub", response_model=HubSettingsOut)
def get_hub(request: Request, db: Db, p: Manage) -> HubSettingsOut:
    admin_pc_only(request)
    return _hub_settings(db, request)


@router.put("/team/hub", response_model=HubSettingsOut)
def set_hub(body: HubSettingsIn, request: Request, db: Db, p: Manage) -> HubSettingsOut:
    """Turn the Team hub on or off. It answers on this PC's Tailscale address only (ADR-0055 T4)."""
    from tubeforge.team import hub

    admin_pc_only(request)
    require_recent_reauth(p)
    system = _system(db)
    address = system.hub_address
    if body.enabled:
        wanted = (body.address or "").strip() or request.app.state.tailscale_ip()
        if not wanted:
            raise ProblemError(
                409, "NO_TAILSCALE", "Tailscale is not running on this PC",
                "Install Tailscale and sign in (tubeforge.ps1 install-tailscale), then try again.",
            )  # fmt: skip
        try:
            address = hub.normalise(wanted)
        except HubError as exc:
            raise ProblemError(422, exc.code, "Not a Tailscale address", exc.message) from exc
    system.hub_enabled, system.hub_address = body.enabled, address
    record(
        db, actor=p.actor, action="team.hub_changed", entity_type="system_settings", entity_id="1",
        details={"enabled": body.enabled, "address": address},
        ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    db.commit()
    return _hub_settings(db, request)


@router.post("/team/admin-activate", response_model=TeamStatusOut, dependencies=[Depends(public)])
def admin_activate(body: ActivateIn, request: Request, db: Db) -> TeamStatusOut:
    """Open a new Admin PC (C3) with the owner's Admin licence (D-18). It must name this PC."""
    try:
        found, made = worker_pc.activate_admin(
            db, request.app.state.settings, request.app.state.secret_box, body.licence, body.password
        )
    except lic.LicenceError as exc:
        status = 422 if exc.code in ("PASSWORD_NEEDED", "PASSWORD_WEAK", "ADMIN_LICENCE_INVALID") else 409
        raise ProblemError(status, exc.code, "The Admin licence did not open this PC", exc.message) from exc
    assert found.admin_licence is not None
    record(
        db, actor=SYSTEM, action="team.admin_activated", entity_type="admin_licence",
        entity_id=str(found.admin_licence.licence_id),
        details={"email": found.admin_licence.email, "new_account": made,
                 "owner_key": found.admin_licence.owner_fingerprint},
        ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    db.commit()
    return _status(db, request)


# ------------------------------------------------------------------------------ name and logo
class BrandOut(BaseModel):
    name: str | None = Field(description='Shown instead of "TubeForge"; empty: TubeForge.')
    has_logo: bool
    logo_type: str | None
    editable: bool = Field(description="Set on an Admin PC; a team member PC shows its Admin's.")


class BrandIn(BaseModel):
    name: str | None = Field(default=None, max_length=60)


class LogoIn(BaseModel):
    data_base64: str = Field(min_length=8, max_length=80_000)


_MAGIC = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}


def _logo_type(data: bytes) -> str | None:
    for magic, kind in _MAGIC.items():
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def current_brand(db: Db, request: Request) -> lic.Brand | None:
    """The name and logo this PC shows: its own (Admin PC) or its Admin's (team member PC)."""
    if request.app.state.settings.edition == "team":
        found = worker_pc.state(db, request.app.state.settings)
        return found.licence.brand if found.licence else None
    row = db.get(SystemSettings, 1)
    if row is None or not (row.brand_name or "").strip():
        return None
    return lic.Brand(name=row.brand_name or "", logo=row.brand_logo, logo_type=row.brand_logo_type)


def _brand_out(db: Db, request: Request) -> BrandOut:
    brand = current_brand(db, request)
    return BrandOut(
        name=brand.name if brand else None, has_logo=bool(brand and brand.logo),
        logo_type=brand.logo_type if brand and brand.logo else None,
        editable=request.app.state.settings.edition != "team",
    )  # fmt: skip


@router.get("/brand", response_model=BrandOut, dependencies=[Depends(public)])
def get_brand(request: Request, db: Db) -> BrandOut:
    return _brand_out(db, request)


@router.get("/brand/logo", dependencies=[Depends(public)], response_class=Response)
def get_brand_logo(request: Request, db: Db) -> Response:
    brand = current_brand(db, request)
    if brand is None or not brand.logo or not brand.logo_type:
        raise ProblemError(404, "NOT_FOUND", "No logo", "This PC shows the TubeForge logo.")
    return Response(
        brand.logo, media_type=brand.logo_type,
        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
    )  # fmt: skip


def _system(db: Db) -> SystemSettings:
    row = db.get(SystemSettings, 1)
    if row is None:  # pragma: no cover - migrations not run
        raise ProblemError(409, "NOT_READY", "Not ready", "Run setup again.")
    return row


@router.put("/brand", response_model=BrandOut)
def set_brand(body: BrandIn, request: Request, db: Db, p: Manage) -> BrandOut:
    """Your own name instead of "TubeForge" (Admin PC); team member PCs get it with their next licence."""
    admin_pc_only(request)
    row = _system(db)
    row.brand_name = (body.name or "").strip() or None
    record(
        db, actor=p.actor, action="brand.changed", entity_type="system_settings", entity_id="1",
        details={"name": row.brand_name}, ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    db.commit()
    return _brand_out(db, request)


@router.put("/brand/logo", response_model=BrandOut)
def set_brand_logo(body: LogoIn, request: Request, db: Db, p: Manage) -> BrandOut:
    """A PNG, JPEG or WebP logo of up to 48 KB (no SVG: it can carry scripts)."""
    admin_pc_only(request)
    try:
        data = base64.b64decode(body.data_base64.split(",")[-1], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ProblemError(422, "LOGO_INVALID", "Logo", "This file could not be read.") from exc
    kind = _logo_type(data)
    if kind is None:
        raise ProblemError(422, "LOGO_TYPE", "Logo", "Use a PNG, JPEG or WebP picture.")
    if len(data) > lic.LOGO_MAX_BYTES:
        raise ProblemError(
            422,
            "LOGO_TOO_BIG",
            "Logo",
            "The logo is larger than 48 KB. Use a smaller picture (about 256 × 256).",
        )
    row = _system(db)
    if not row.brand_name:
        raise ProblemError(409, "BRAND_NAME_FIRST", "Logo", "Save your own name first, then the logo.")
    row.brand_logo, row.brand_logo_type = data, kind
    record(
        db, actor=p.actor, action="brand.logo_changed", entity_type="system_settings", entity_id="1",
        details={"type": kind, "bytes": len(data)}, ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    db.commit()
    return _brand_out(db, request)


@router.delete("/brand/logo", response_model=BrandOut)
def delete_brand_logo(request: Request, db: Db, p: Manage) -> BrandOut:
    admin_pc_only(request)
    row = _system(db)
    row.brand_logo = row.brand_logo_type = None
    record(
        db, actor=p.actor, action="brand.logo_removed", entity_type="system_settings", entity_id="1",
        details={}, ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    db.commit()
    return _brand_out(db, request)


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
        saved=row.token_enc is not None, last_seen_at=row.last_seen_at, last_version=row.last_version,
        last_report=row.last_report,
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
    out = sign_licence(db, request, p, user, role, body.pc_code, body.days)
    db.commit()
    return out


def sign_licence(
    db: Db, request: Request, p: Principal, user: User, role: str, pc_code: str, days: int | None,
    *, via: str | None = None, pc_key: bytes | None = None,
) -> IssuedOut:  # fmt: skip
    """Sign, save (sealed) and log a licence for this person on one PC; earlier ones are revoked."""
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
        id=uuid7(), user_id=user.id, machine_id=machine.normalise(pc_code), role=role, channels=channels,
        issued_by=p.user.id, issued_at=now, expires_at=now + timedelta(days=days) if days else None,
        pc_public_key=pc_key,
    )  # fmt: skip
    db.add(row)
    db.flush()
    system = db.get(SystemSettings, 1)
    hub_address = system.hub_address if system and system.hub_enabled else None
    token = lic.sign(
        db, request.app.state.secret_box, licence_id=row.id, email=user.email, display_name=user.display_name,
        role=role, channels=channels, machine_id=row.machine_id, issued_at=now, expires_at=row.expires_at,
        brand=current_brand(db, request), hub=hub_address,
    )  # fmt: skip
    secrets: SecretBox = request.app.state.secret_box
    sealed = secrets.seal(
        token.encode(), purpose=LICENCE_SEAL_PURPOSE, associated=aad("licences", "token_enc", str(row.id))
    )
    row.token_enc, row.key_id = sealed.ciphertext, sealed.key_id
    details: dict[str, object] = {
        "email": user.email, "role": role, "pc": machine.pretty(row.machine_id), "days": days,
    }  # fmt: skip
    if via:
        details["via"] = via
    record(
        db, actor=p.actor, action="licence.issued", entity_type="licence", entity_id=str(row.id),
        details=details, ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    return IssuedOut(licence=licence_out(row, now), token=token, file_name=_file_name(user.email))


def licence_token(request: Request, row: Licence) -> str:
    """Open a saved licence key (the caller checks it was saved)."""
    assert row.token_enc is not None and row.key_id is not None
    box: SecretBox = request.app.state.secret_box
    return box.open(
        row.token_enc, key_id=row.key_id, purpose=LICENCE_SEAL_PURPOSE,
        associated=aad("licences", "token_enc", str(row.id)),
    ).decode()  # fmt: skip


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
    token = licence_token(request, row)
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


# ------------------------------------------------------------------- Admin licences (C1 only, D-18)
class AdminLicenceOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    brand_name: str | None
    pc_code: str
    issued_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    status: str = Field(description="ACTIVE, EXPIRED or REVOKED")


class AdminLicencesOut(BaseModel):
    owner_pc: bool = Field(description="Only the owner's Admin PC makes Admin licences (D-18 c).")
    this_pc: AdminLicenceSummary | None = Field(
        description="On a new Admin PC (C3): the Admin licence that opens it."
    )
    items: list[AdminLicenceOut]


class AdminLicenceIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=120)
    brand_name: str | None = Field(default=None, max_length=60)
    pc_code: str = Field(min_length=20, max_length=40)
    days: int = Field(default=365, ge=1, le=alic.MAX_DAYS, description="Every Admin licence ends (D-18 b).")


class AdminIssuedOut(BaseModel):
    licence: AdminLicenceOut
    token: str = Field(
        description="The Admin licence text: send it to the new Admin (or as a .tfadmin file)."
    )
    file_name: str


ADMIN_SEAL_PURPOSE = "team.admin_licence_token"


def _admin_out(row: AdminLicence, now: datetime | None = None) -> AdminLicenceOut:
    when = now or datetime.now(UTC)
    status = "REVOKED" if row.revoked_at else "EXPIRED" if row.expires_at <= when else "ACTIVE"
    return AdminLicenceOut(
        id=row.id, email=row.email, display_name=row.display_name, brand_name=row.brand_name,
        pc_code=machine.pretty(row.machine_id), issued_at=row.issued_at, expires_at=row.expires_at,
        revoked_at=row.revoked_at, status=status,
    )  # fmt: skip


def _owner_pc_only(db: Db, request: Request) -> None:
    admin_pc_only(request)
    if not worker_pc.is_owner_pc(db):
        raise ProblemError(
            403, "ONLY_OWNER_PC", "Owner's PC only",
            "Admin licences are made only on the owner's Admin PC. This Admin PC cannot make them.",
        )  # fmt: skip


@router.get("/admin-licences", response_model=AdminLicencesOut)
def list_admin_licences(request: Request, db: Db, p: Manage) -> AdminLicencesOut:
    admin_pc_only(request)
    found = worker_pc.state(db, request.app.state.settings)
    this_pc = (
        AdminLicenceSummary(
            email=found.admin_licence.email, display_name=found.admin_licence.display_name,
            expires_at=found.admin_licence.expires_at, owner_key=found.admin_licence.owner_fingerprint,
        )
        if found.admin_licence
        else None
    )  # fmt: skip
    owner = worker_pc.is_owner_pc(db)
    rows = db.scalars(select(AdminLicence).order_by(AdminLicence.issued_at.desc())).all() if owner else []
    return AdminLicencesOut(owner_pc=owner, this_pc=this_pc, items=[_admin_out(r) for r in rows])


def _admin_file_name(email: str) -> str:
    return f"{email.split('@')[0]}.tfadmin"


@router.post("/admin-licences", response_model=AdminIssuedOut, status_code=201)
def issue_admin_licence(body: AdminLicenceIn, request: Request, db: Db, p: Manage) -> AdminIssuedOut:
    """Make an Admin licence for a new, separate Admin PC (password re-entry first; owner's PC only)."""
    _owner_pc_only(db, request)
    require_recent_reauth(p)
    if not machine.is_code(body.pc_code):
        raise ProblemError(
            422, "PC_CODE_INVALID", "PC code",
            "A PC code has 20 letters and digits, like ABCDE-FGHIJ-KLMNO-PQRST.",
        )  # fmt: skip
    if not EMAIL_RE.match(body.email.strip()):
        raise ProblemError(422, "EMAIL_INVALID", "E-mail", "That e-mail address does not look valid.")
    if db.scalar(select(User.id).where(User.email == body.email.strip(), User.deleted_at.is_(None))):
        raise ProblemError(
            409, "EMAIL_ON_THIS_PC", "Already on this PC",
            "This e-mail address is an account on your own PC. A new Admin uses their own Gmail.",
        )  # fmt: skip
    now = datetime.now(UTC)
    email = body.email.strip().lower()
    db.execute(  # one Admin, one PC: a new Admin licence for the same person replaces the earlier ones
        update(AdminLicence)
        .where(AdminLicence.email == email, AdminLicence.revoked_at.is_(None))
        .values(revoked_at=now, revoked_by=p.user.id)
    )
    licence_id = uuid7()
    brand = (body.brand_name or "").strip() or None
    pc_id = machine.normalise(body.pc_code)
    expires = now + timedelta(days=body.days)
    token = alic.sign(
        db, request.app.state.secret_box, licence_id=licence_id, email=email,
        display_name=body.display_name.strip(), brand_name=brand, machine_id=pc_id,
        issued_at=now, expires_at=expires,
    )  # fmt: skip
    box: SecretBox = request.app.state.secret_box
    sealed = box.seal(
        token.encode(), purpose=ADMIN_SEAL_PURPOSE,
        associated=aad("admin_licences", "token_enc", str(licence_id)),
    )  # fmt: skip
    row = AdminLicence(
        id=licence_id, email=email, display_name=body.display_name.strip(), brand_name=brand,
        machine_id=pc_id, issued_by=p.user.id, issued_at=now, expires_at=expires,
        token_enc=sealed.ciphertext, key_id=sealed.key_id,
    )  # fmt: skip
    db.add(row)
    db.flush()
    record(
        db, actor=p.actor, action="admin_licence.issued", entity_type="admin_licence", entity_id=str(row.id),
        details={"email": email, "pc": machine.pretty(pc_id), "days": body.days, "brand": brand},
        ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    out = AdminIssuedOut(licence=_admin_out(row, now), token=token, file_name=_admin_file_name(email))
    db.commit()
    return out


@router.post("/admin-licences/{licence_id}/key", response_model=AdminIssuedOut)
def show_admin_licence_key(licence_id: uuid.UUID, request: Request, db: Db, p: Manage) -> AdminIssuedOut:
    """Show a saved Admin licence again (password re-entry first; recorded in the audit log)."""
    _owner_pc_only(db, request)
    require_recent_reauth(p)
    row = db.get(AdminLicence, licence_id)
    if row is None:
        raise ProblemError(404, "NOT_FOUND", "Not found", "There is no such Admin licence.")
    box: SecretBox = request.app.state.secret_box
    token = box.open(
        row.token_enc, key_id=row.key_id, purpose=ADMIN_SEAL_PURPOSE,
        associated=aad("admin_licences", "token_enc", str(row.id)),
    ).decode()  # fmt: skip
    record(
        db, actor=p.actor, action="admin_licence.key_shown", entity_type="admin_licence",
        entity_id=str(row.id), details={"email": row.email},
        ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip
    out = AdminIssuedOut(licence=_admin_out(row), token=token, file_name=_admin_file_name(row.email))
    db.commit()
    return out


@router.post("/admin-licences/{licence_id}/revoke", response_model=AdminLicenceOut)
def revoke_admin_licence(licence_id: uuid.UUID, request: Request, db: Db, p: Manage) -> AdminLicenceOut:
    """Revoke an Admin licence (password re-entry first). Until the hub check-in (T4) reaches that PC,
    its end date is what stops it."""
    _owner_pc_only(db, request)
    require_recent_reauth(p)
    row = db.get(AdminLicence, licence_id)
    if row is None:
        raise ProblemError(404, "NOT_FOUND", "Not found", "There is no such Admin licence.")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        row.revoked_by = p.user.id
        record(
            db, actor=p.actor, action="admin_licence.revoked", entity_type="admin_licence",
            entity_id=str(row.id), details={"email": row.email},
            ip=client_ip(request), request_id=request_id(request),
        )  # fmt: skip
    out = _admin_out(row)
    db.commit()
    return out
