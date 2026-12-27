"""A worker PC (Team edition): is it open, and activating it with a licence (ADR-0055, T2).

- Until a licence for *this* PC is installed, the PC is locked: nobody can sign in, and every
  signed-in route answers 423 ``LICENCE_REQUIRED`` (checked in ``api.deps``).
- The first activation pins the Admin's public key. Later licences (renewals, a new role) must
  come from the same Admin.
- Activation makes the licence holder's local account (or keeps it on a renewal). There is no Admin
  account on a worker PC, and never an OWNER role.
- Revocation reaches the PC at its daily check-in with the Admin's hub (step T4).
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
from tubeforge.db.models import InstalledLicence, Role, User, UserRole
from tubeforge.db.models import Session as SessionRow
from tubeforge.team import machine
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


def pc_code(settings: Settings) -> tuple[str | None, str | None]:
    try:
        return machine.this_pc(settings.env), None
    except machine.MachineIdError as exc:
        return None, str(exc)


def state(db: Session, settings: Settings, now: datetime | None = None) -> PcState:
    if settings.edition != "team":
        from tubeforge.team import admin_pin
        from tubeforge.team.licence import admin_public_key

        locked = admin_pin.problem(admin_public_key(db))
        if locked:  # only the owner's PC is an Admin PC (owner, 2026-12-27)
            return PcState(
                edition=settings.edition, pc_code=None, licensed=False, code=locked[0], message=locked[1]
            )
        return PcState(edition=settings.edition, pc_code=None, licensed=True)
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
    return PcState("team", code, True, licence=data, user_id=row.user_id)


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
    db.flush()
    return PcState("team", code, True, licence=data, user_id=user.id), made
