"""A worker PC (Team edition): is it open, and activating it with a licence (ADR-0055, T2).

- Until a licence for *this* PC is installed, the PC is locked: nobody can sign in, and every
  signed-in route answers 423 ``LICENCE_REQUIRED`` (checked in ``api.deps``).
- The first activation pins the Admin's public key. Later licences (renewals, a new role) must
  come from the same Admin.
- Activation makes the licence holder's local account (or keeps it on a renewal). There is no Admin
  account on a worker PC, and never an OWNER role.
- Revocation reaches the PC at its check-in with the Admin's hub (T4, ``hub_member``). A licence
  that names a hub locks the PC when the hub answers REVOKED, or after 7 days without a good
  check-in (it opens again at the next good one). A licence without a hub works as before.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tubeforge.auth import passwords
from tubeforge.config import Settings
from tubeforge.db.ids import uuid7
from tubeforge.db.models import InstalledAdminLicence, InstalledLicence, Role, SystemSettings, User, UserRole
from tubeforge.db.models import Session as SessionRow
from tubeforge.secrets import SecretBox
from tubeforge.team import admin_licence, admin_pin, machine
from tubeforge.team.admin_licence import AdminLicenceData
from tubeforge.team.licence import LicenceData, LicenceError, check


@dataclass(frozen=True)
class PcState:
    edition: str
    pc_code: str | None
    licensed: bool
    code: str | None = None  # why not: LICENCE_REQUIRED, LICENCE_OTHER_PC, LICENCE_EXPIRED, …
    message: str | None = None
    licence: LicenceData | None = None
    user_id: uuid.UUID | None = None
    admin_licence: AdminLicenceData | None = None  # a new Admin PC (C3) opened by the owner's licence


def pc_code(settings: Settings) -> tuple[str | None, str | None]:
    try:
        return machine.this_pc(settings.env), None
    except machine.MachineIdError as exc:
        return None, str(exc)


def state(db: Session, settings: Settings, now: datetime | None = None) -> PcState:
    if settings.edition != "team":
        return _admin_state(db, settings, now)
    code, problem = pc_code(settings)
    if code is None:
        return PcState(
            "team", None, False, "PC_CODE_UNKNOWN",
            f"TubeForge could not read this PC's code ({problem}). Restart the PC and try again.",
        )  # fmt: skip
    row = db.get(InstalledLicence, 1)
    if row is None:
        return PcState(
            "team", code, False, "LICENCE_REQUIRED",
            "This PC has no licence yet. Send this PC's code to your Admin and paste the licence they send.",
        )  # fmt: skip
    try:
        data = check(row.token, this_pc=code, pinned_key=row.admin_public_key, now=now)
    except LicenceError as exc:
        return PcState("team", code, False, exc.code, exc.message)
    if row.revoked_at is not None:
        return PcState(
            "team", code, False, "LICENCE_REVOKED",
            "Your Admin revoked this PC's licence. Your work stays on this PC. "
            "Ask your Admin for a new licence.",
            licence=data,
        )  # fmt: skip
    if data.hub:
        from tubeforge.team.hub import OFFLINE_LOCK

        last = max(row.last_ok_at or row.installed_at, row.installed_at)
        if (now or datetime.now(UTC)) - last >= OFFLINE_LOCK:
            return PcState(
                "team", code, False, "HUB_OFFLINE",
                "This PC has not reached your Admin's PC for 7 days. Turn Tailscale on, make sure your "
                "Admin's TubeForge is running, then press Check now.",
                licence=data,
            )  # fmt: skip
    return PcState("team", code, True, licence=data, user_id=row.user_id)


def _admin_state(db: Session, settings: Settings, now: datetime | None) -> PcState:
    """Admin edition: the owner's PC (C1, pinned key), or a new Admin PC (C3) with a valid Admin licence."""
    from tubeforge.team.licence import admin_public_key

    edition = settings.edition
    installed = db.get(InstalledAdminLicence, 1)
    if installed is None:
        locked = admin_pin.problem(admin_public_key(db))
        if locked is None:
            return PcState(edition=edition, pc_code=None, licensed=True)
        # Locked: show this PC's code, so a new Admin can ask the owner for an Admin licence (D-18).
        return PcState(edition, pc_code(settings)[0], False, locked[0], locked[1])
    code, problem = pc_code(settings)
    if code is None:
        return PcState(
            edition, None, False, "PC_CODE_UNKNOWN",
            f"TubeForge could not read this PC's code ({problem}). Restart the PC and try again.",
        )  # fmt: skip
    try:
        data = admin_licence.check(installed.token, this_pc=code, now=now)
    except LicenceError as exc:
        return PcState(edition, code, False, exc.code, exc.message)
    if admin_public_key(db) is None:  # pragma: no cover - a damaged restore
        return PcState(
            edition,
            code,
            False,
            "NO_ADMIN_KEY",
            "This PC's Admin key is missing: paste the licence again.",
        )
    return PcState(edition, code, True, admin_licence=data)


def is_owner_pc(db: Session) -> bool:
    """Only the owner's Admin PC (C1) makes Admin licences; a new Admin PC (C3) never does (D-18 c)."""
    from tubeforge.team.licence import admin_public_key

    if db.get(InstalledAdminLicence, 1) is not None:
        return False
    return admin_pin.is_owner_key(admin_public_key(db))


def activate_admin(
    db: Session,
    settings: Settings,
    box: SecretBox,
    token: str,
    password: str | None,
    now: datetime | None = None,
) -> tuple[PcState, bool]:
    """Open a new Admin PC (C3) with the owner's Admin licence. Returns the state and whether the
    Admin account was made now (the first time; a renewal or a move keeps it and its password)."""
    from tubeforge.team.licence import ensure_admin_key

    if settings.edition == "team":
        raise LicenceError(
            "TEAM_EDITION", "This is a team member PC: paste the licence from your Admin instead."
        )
    if db.get(InstalledAdminLicence, 1) is None and _admin_state(db, settings, now).licensed:
        # The owner's Admin PC (C1) is open with the pinned key: nothing to paste here.
        raise LicenceError("OWNERS_PC", "This Admin PC is already open: it needs no Admin licence.")
    code, problem = pc_code(settings)
    if code is None:
        raise LicenceError("PC_CODE_UNKNOWN", f"TubeForge could not read this PC's code ({problem}).")
    data = admin_licence.check(token, this_pc=code, now=now)
    installed = db.get(InstalledAdminLicence, 1)
    if installed is not None and installed.email.lower() != data.email.lower():
        raise LicenceError(
            "ADMIN_LICENCE_OTHER_PERSON",
            f"This Admin PC belongs to {installed.email}. This Admin licence is for someone else.",
        )
    when = now or datetime.now(UTC)
    owners = list(
        db.scalars(
            select(User)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(Role.name == "OWNER", User.deleted_at.is_(None))
        )
    )
    made = not owners
    if made:
        if not password:
            raise LicenceError(
                "PASSWORD_NEEDED", "Choose your password for this PC (at least 12 characters)."
            )
        problems = passwords.password_problems(password, user_inputs=[data.email, data.display_name])
        if problems:
            raise LicenceError("PASSWORD_WEAK", " ".join(problems))
        owner_role = db.scalar(select(Role.id).where(Role.name == "OWNER"))
        if owner_role is None:  # pragma: no cover - migrations not run
            raise LicenceError("NOT_READY", "Roles are missing: run setup again.")
        user = db.scalar(select(User).where(User.email == data.email))
        if user is None:
            user = User(id=uuid7(), email=data.email, display_name=data.display_name, password_hash="")
            db.add(user)
        user.deleted_at = None
        user.display_name = data.display_name
        user.password_hash = passwords.hash_password(password)
        db.flush()
        db.add(UserRole(user_id=user.id, role_id=owner_role, channel_id=None))
    elif not any(u.email.lower() == data.email.lower() for u in owners):
        raise LicenceError(
            "ADMIN_LICENCE_OTHER_PERSON",
            "This PC already has an Admin account with another e-mail address. The Admin licence must "
            "name that address.",
        )
    ensure_admin_key(db, box)  # this PC's own Admin key: signs the licences for its own team
    if installed is None:
        installed = InstalledAdminLicence(id=1, email=data.email)
        db.add(installed)
    installed.token = "".join(token.split())
    installed.licence_id = data.licence_id
    installed.email = data.email
    installed.installed_at = when
    system = db.get(SystemSettings, 1)
    if system is not None and data.brand_name and not system.brand_name:
        system.brand_name = data.brand_name
    db.flush()
    return PcState(settings.edition, code, True, admin_licence=data), made


def _set_role(db: Session, user_id: uuid.UUID, role: str) -> None:
    role_id = db.scalar(select(Role.id).where(Role.name == role))
    if role_id is None:  # pragma: no cover - migrations not run
        raise LicenceError("NOT_READY", "Roles are missing: run setup again.")
    db.query(UserRole).filter(UserRole.user_id == user_id).delete()
    db.add(UserRole(user_id=user_id, role_id=role_id, channel_id=None))


def activate(
    db: Session, settings: Settings, token: str, password: str | None, now: datetime | None = None
) -> tuple[PcState, bool]:
    """Install a licence on this PC. Returns the new state and whether a new account was made.

    A renewal for the same person keeps their password (a password in the request is ignored then,
    so nobody at the PC can take over the account with a licence). A licence for another person
    replaces the earlier holder, who is signed out and can no longer sign in here.
    """
    if settings.edition != "team":
        raise LicenceError("NOT_TEAM_EDITION", "This is the Admin's PC; licences are for worker PCs.")
    code, problem = pc_code(settings)
    if code is None:
        raise LicenceError("PC_CODE_UNKNOWN", f"TubeForge could not read this PC's code ({problem}).")
    row = db.get(InstalledLicence, 1)
    data = check(token, this_pc=code, pinned_key=row.admin_public_key if row else None, now=now)
    when = now or datetime.now(UTC)

    user = db.scalar(select(User).where(User.email == data.email))
    made = user is None or user.deleted_at is not None
    if made:
        if not password:
            raise LicenceError(
                "PASSWORD_NEEDED", "Choose your password for this PC (at least 12 characters)."
            )
        problems = passwords.password_problems(password, user_inputs=[data.email, data.display_name])
        if problems:
            raise LicenceError("PASSWORD_WEAK", " ".join(problems))
        if user is None:
            user = User(id=uuid7(), email=data.email, display_name=data.display_name, password_hash="")
            db.add(user)
        user.deleted_at = None
        user.password_hash = passwords.hash_password(password)
    assert user is not None
    user.display_name = data.display_name
    db.flush()
    _set_role(db, user.id, data.role)

    if row is not None and row.user_id != user.id:  # the PC goes to another person
        db.execute(update(User).where(User.id == row.user_id).values(deleted_at=when))
        db.execute(
            update(SessionRow)
            .where(SessionRow.user_id == row.user_id, SessionRow.revoked_at.is_(None))
            .values(revoked_at=when)
        )
    if row is None:
        row = InstalledLicence(id=1, admin_public_key=data.admin_public_key)
        db.add(row)
    row.token = "".join(token.split())
    row.licence_id = data.licence_id
    row.user_id = user.id
    row.installed_at = when
    row.hub = data.hub
    row.revoked_at, row.checkin_problem, row.last_ok_at, row.last_checkin_at = None, None, None, None
    db.flush()
    return PcState("team", code, True, licence=data, user_id=user.id), made
