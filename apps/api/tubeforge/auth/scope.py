"""Channel scope (Phase 15T step T1, ADR-0055): a user other than the Admin sees and changes only the
channels given to them.

The scope is enforced where the data is read, not route by route. When a request's user is not the
Admin, :func:`limit` puts that user's channels on the database session. For every ORM ``SELECT`` in
that session, including ``Session.get`` and relationship loads, the session then adds:

- channels: ``id IN (their channels)``;
- every table with a ``channel_id``: ``channel_id IN (their channels)``, plus rows with no channel
  where the column allows that (the shared library, system notices).

Another channel's video, idea, render, upload or report is therefore simply not found (404), and
every list holds only their channels. A route cannot forget the check, because no route makes it.
Workers and the CLI never set a scope: they work for the whole PC, as before.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import event, or_, select
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from tubeforge.db.models import Base, Channel, UserChannel, UserRole

SCOPE_KEY = "tubeforge_channel_scope"
#: Tables read before the scope exists, or that hold the scope itself.
_UNSCOPED = {UserRole, UserChannel}


def _models() -> list[tuple[type[Any], bool]]:
    out: list[tuple[type[Any], bool]] = []
    for mapper in Base.registry.mappers:
        cls = mapper.class_
        if cls in _UNSCOPED or "channel_id" not in mapper.columns:
            continue
        out.append((cls, bool(mapper.columns["channel_id"].nullable)))
    return out


_SCOPED: list[tuple[type[Any], bool]] | None = None


def channels_of(db: Session, user_id: uuid.UUID) -> frozenset[uuid.UUID]:
    return frozenset(db.scalars(select(UserChannel.channel_id).where(UserChannel.user_id == user_id)))


def limit(db: Session, channel_ids: frozenset[uuid.UUID]) -> None:
    """From now on this session reads only these channels."""
    db.info[SCOPE_KEY] = frozenset(channel_ids)


def current(db: Session) -> frozenset[uuid.UUID] | None:
    """The channels this session is limited to, or None for the whole PC (the Admin, workers)."""
    found: frozenset[uuid.UUID] | None = db.info.get(SCOPE_KEY)
    return found


def allows(db: Session, channel_id: uuid.UUID | None) -> bool:
    scope = current(db)
    return scope is None or (channel_id is not None and channel_id in scope)


def grant(db: Session, user_id: uuid.UUID, channel_id: uuid.UUID, *, by: uuid.UUID | None) -> None:
    """Give a channel to a user (idempotent). A user who made the channel gets it at once."""
    if db.get(UserChannel, (user_id, channel_id)) is None:
        db.add(UserChannel(user_id=user_id, channel_id=channel_id, granted_by=by))
        db.flush()
    scope = current(db)
    if scope is not None and db.info.get("tubeforge_scope_user") == user_id:
        limit(db, scope | {channel_id})


def made_by(db: Session, channel_id: uuid.UUID) -> None:
    """A user other than the Admin made a channel: it is theirs to work on (the Admin sees all)."""
    user_id = db.info.get("tubeforge_scope_user")
    if current(db) is not None and user_id is not None:
        grant(db, user_id, channel_id, by=user_id)


@event.listens_for(Session, "do_orm_execute")
def _only_their_channels(state: ORMExecuteState) -> None:
    scope: frozenset[uuid.UUID] | None = state.session.info.get(SCOPE_KEY)
    if scope is None or not state.is_select or state.execution_options.get("whole_pc"):
        return
    global _SCOPED
    if _SCOPED is None:
        _SCOPED = _models()
    ids = list(scope)
    options: list[Any] = [with_loader_criteria(Channel, Channel.id.in_(ids), include_aliases=True)]
    for cls, nullable in _SCOPED:
        column = cls.channel_id
        criteria = or_(column.is_(None), column.in_(ids)) if nullable else column.in_(ids)
        options.append(with_loader_criteria(cls, criteria, include_aliases=True))
    state.statement = state.statement.options(*options)
