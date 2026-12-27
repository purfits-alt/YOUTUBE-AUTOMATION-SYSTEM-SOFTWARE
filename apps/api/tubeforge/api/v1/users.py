"""Users and roles on this PC (Phase 15T step T1, ADR-0055, TEAM_ROLES_PLAN §2).

The Admin (the owner, role OWNER) adds team members with a role (Editor, Author or Subscriber) and
the channels they work on, changes them, and removes them. A team member signs in with the e-mail and
the first password the Admin chose, then sets their own password and two-step sign-in.

Every change needs ``settings.manage`` (the Admin only) and the Admin's password within the last
5 minutes. The Admin account itself is never changed or removed here. Invitations by e-mail and other
PCs come in steps T3 and T4.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from tubeforge.api.deps import Db, Principal, client_ip, request_id, require, require_recent_reauth
from tubeforge.api.errors import ProblemError
from tubeforge.api.v1.team import LicenceOut, admin_pc_only, licence_out
from tubeforge.audit import record
from tubeforge.auth import passwords, scope
from tubeforge.auth.permissions import PERMISSIONS, ROLE_DESCRIPTIONS, ROLE_PERMISSIONS, TEAM_ROLES
from tubeforge.db.ids import uuid7
from tubeforge.db.models import Channel, Licence, Role, User, UserChannel, UserRole
from tubeforge.db.models import Session as SessionRow
from tubeforge.team import licence as lic

router = APIRouter(tags=["users"])
Manage = Annotated[Principal, Depends(require("settings.manage"))]
TeamRole = Literal["EDITOR", "AUTHOR", "SUBSCRIBER"]
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
assert set(TeamRole.__args__) == set(TEAM_ROLES)  # type: ignore[attr-defined]


class TeamRoleOut(BaseModel):
    name: str
    description: str
    permissions: list[str]
    team: bool = Field(description="Offered when adding a user (Editor, Author, Subscriber).")


class TeamChannelOut(BaseModel):
    id: uuid.UUID
    name: str


class TeamMemberOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    role: str
    admin: bool
    channels: list[TeamChannelOut] = Field(description="Empty for the Admin, who has every channel.")
    two_step: bool
    last_login_at: datetime | None
    created_at: datetime
    licences: list[LicenceOut] = Field(default_factory=list, description="PC licences, newest first (T2).")


class TeamOut(BaseModel):
    items: list[TeamMemberOut]
    roles: list[TeamRoleOut]
    channels: list[TeamChannelOut] = Field(description="Every channel on this PC, to give to a user.")
    admin_key: str | None = Field(description="This PC's Admin key fingerprint (it signs PC licences).")


class TeamMemberIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=120)
    role: TeamRole
    channel_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    password: str = Field(
        min_length=passwords.MIN_LENGTH,
        max_length=200,
        description="The first password; the user changes it after signing in.",
    )


class TeamMemberPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: TeamRole | None = None
    channel_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)


def _role(db: Db, user_id: uuid.UUID) -> str:
    names = set(
        db.scalars(
            select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)
        )
    )
    if "OWNER" in names:
        return "OWNER"
    return next(iter(sorted(names)), "NONE")


def _user_out(db: Db, user: User) -> TeamMemberOut:
    role = _role(db, user.id)
    channels = (
        []
        if role == "OWNER"
        else [
            TeamChannelOut(id=c.id, name=c.name)
            for c in db.scalars(
                select(Channel)
                .join(UserChannel, UserChannel.channel_id == Channel.id)
                .where(UserChannel.user_id == user.id)
                .order_by(Channel.name)
            )
        ]
    )
    licences = [
        licence_out(row)
        for row in db.scalars(
            select(Licence).where(Licence.user_id == user.id).order_by(Licence.issued_at.desc()).limit(10)
        )
    ]
    return TeamMemberOut(
        id=user.id, email=user.email, display_name=user.display_name, role=role, admin=role == "OWNER",
        channels=channels, two_step=user.totp_enabled, last_login_at=user.last_login_at,
        created_at=user.created_at, licences=licences,
    )  # fmt: skip


def _channels(db: Db, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    wanted = list(dict.fromkeys(ids))
    found = set(db.scalars(select(Channel.id).where(Channel.id.in_(wanted), Channel.deleted_at.is_(None))))
    missing = [str(i) for i in wanted if i not in found]
    if missing:
        raise ProblemError(422, "CHANNEL_NOT_FOUND", "Unknown channel", f"No such channel: {missing[0]}.")
    return wanted


def _set_role(db: Db, user_id: uuid.UUID, role: str) -> None:
    row = db.scalar(select(Role).where(Role.name == role))
    if row is None:
        raise ProblemError(503, "NOT_READY", "Not ready", "Roles are missing: run 'tubeforge-db upgrade'.")
    db.query(UserRole).filter(UserRole.user_id == user_id).delete()
    db.add(UserRole(user_id=user_id, role_id=row.id, channel_id=None))


def _set_channels(db: Db, user_id: uuid.UUID, ids: list[uuid.UUID], by: uuid.UUID) -> None:
    db.query(UserChannel).filter(UserChannel.user_id == user_id).delete()
    db.flush()
    for cid in ids:
        scope.grant(db, user_id, cid, by=by)


def _member(db: Db, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise ProblemError(404, "NOT_FOUND", "Not found", "There is no such user.")
    if _role(db, user.id) == "OWNER":
        raise ProblemError(
            409, "ADMIN_USER", "The Admin", "The Admin account is not changed here (it has every right)."
        )
    return user


def _audit(request: Request, db: Db, p: Principal, action: str, user: User, **details: Any) -> None:
    record(
        db, actor=p.actor, action=action, entity_type="user", entity_id=str(user.id),
        details={"email": user.email, **details}, ip=client_ip(request), request_id=request_id(request),
    )  # fmt: skip


@router.get("/users", response_model=TeamOut)
def list_users(request: Request, db: Db, _: Manage) -> TeamOut:
    admin_pc_only(request)
    users = db.scalars(select(User).where(User.deleted_at.is_(None)).order_by(User.created_at))
    roles = [
        TeamRoleOut(
            name=name,
            description=ROLE_DESCRIPTIONS[name],
            permissions=sorted(ROLE_PERMISSIONS[name]),
            team=name in TEAM_ROLES,
        )
        for name in ("OWNER", *TEAM_ROLES)
    ]
    channels = [
        TeamChannelOut(id=c.id, name=c.name)
        for c in db.scalars(select(Channel).where(Channel.deleted_at.is_(None)).order_by(Channel.name))
    ]
    key = lic.admin_public_key(db)
    return TeamOut(
        items=[_user_out(db, u) for u in users], roles=roles, channels=channels,
        admin_key=lic.fingerprint(key) if key else None,
    )  # fmt: skip


@router.post("/users", response_model=TeamMemberOut, status_code=201)
def add_user(body: TeamMemberIn, request: Request, db: Db, p: Manage) -> TeamMemberOut:
    """Add a team member (password re-entry first)."""
    admin_pc_only(request)
    require_recent_reauth(p)
    email = body.email.strip()
    if not EMAIL_RE.match(email):
        raise ProblemError(422, "EMAIL_INVALID", "E-mail address", "That e-mail address does not look valid.")
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise ProblemError(409, "USER_EXISTS", "Already a user", "Someone with that e-mail address exists.")
    problems = passwords.password_problems(body.password, user_inputs=[email, body.display_name])
    if problems:
        raise ProblemError(422, "PASSWORD_WEAK", "Choose a stronger password", " ".join(problems))
    ids = _channels(db, body.channel_ids)
    user = User(
        id=uuid7(), email=email, display_name=body.display_name.strip(),
        password_hash=passwords.hash_password(body.password),
    )  # fmt: skip
    db.add(user)
    db.flush()
    _set_role(db, user.id, body.role)
    _set_channels(db, user.id, ids, p.user.id)
    db.flush()
    db.refresh(user)
    _audit(request, db, p, "user.added", user, role=body.role, channels=[str(i) for i in ids])
    out = _user_out(db, user)
    db.commit()
    return out


@router.patch("/users/{user_id}", response_model=TeamMemberOut)
def change_user(
    user_id: uuid.UUID, body: TeamMemberPatch, request: Request, db: Db, p: Manage
) -> TeamMemberOut:
    """Change a team member's name, role or channels (password re-entry first)."""
    admin_pc_only(request)
    require_recent_reauth(p)
    user = _member(db, user_id)
    changes: dict[str, Any] = {}
    if body.display_name is not None:
        user.display_name = body.display_name.strip()
        changes["display_name"] = user.display_name
    if body.role is not None:
        _set_role(db, user.id, body.role)
        changes["role"] = body.role
    if body.channel_ids is not None:
        ids = _channels(db, body.channel_ids)
        _set_channels(db, user.id, ids, p.user.id)
        changes["channels"] = [str(i) for i in ids]
    db.flush()
    _audit(request, db, p, "user.changed", user, **changes)
    out = _user_out(db, user)
    db.commit()
    return out


@router.post("/users/{user_id}/remove", response_model=TeamMemberOut)
def remove_user(user_id: uuid.UUID, request: Request, db: Db, p: Manage) -> TeamMemberOut:
    """Remove a team member: they are signed out everywhere and cannot sign in again. Their work
    (videos, channels) stays on this PC. Their PC licences are revoked too."""
    admin_pc_only(request)
    require_recent_reauth(p)
    user = _member(db, user_id)
    now = datetime.now(UTC)
    out = _user_out(db, user)
    user.deleted_at = now
    db.execute(
        update(SessionRow)
        .where(SessionRow.user_id == user.id, SessionRow.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.execute(
        update(Licence)
        .where(Licence.user_id == user.id, Licence.revoked_at.is_(None))
        .values(revoked_at=now, revoked_by=p.user.id)
    )
    _audit(request, db, p, "user.removed", user)
    db.commit()
    return out


assert all(set(ROLE_PERMISSIONS[r]) <= set(PERMISSIONS) for r in TEAM_ROLES)
