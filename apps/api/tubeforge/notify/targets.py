"""Where each outside channel delivers, stored encrypted in ``notification_targets`` (Phase 14).

One row per user and channel. ``target_enc`` is AES-GCM JSON (purpose ``notify-target``, AAD
``notification_targets:target_enc:<user>:<channel>``), so a copied row does not decrypt elsewhere.

- TELEGRAM: ``{"token", "bot", "code", "chat_id"}``; verified once the chat is found.
- EMAIL: ``{"host", "port", "username", "password", "from_addr", "to_addr"}``; verified after a test.
- SEMRS: ``{"push_url", "data_url", "key", "daily_summary"}`` (ADR-0051); verified after a test.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.db.ids import uuid7
from tubeforge.db.models import NotificationTarget
from tubeforge.secrets import SecretBox, aad

PURPOSE = "notify-target"


def _aad(user_id: uuid.UUID, channel: str) -> bytes:
    return aad("notification_targets", "target_enc", f"{user_id}:{channel}")


def get_row(db: Session, user_id: uuid.UUID, channel: str) -> NotificationTarget | None:
    return db.scalar(
        select(NotificationTarget).where(
            NotificationTarget.user_id == user_id, NotificationTarget.channel == channel
        )
    )


def load(box: SecretBox, row: NotificationTarget) -> dict[str, Any]:
    raw = box.open(
        row.target_enc, key_id=row.key_id, purpose=PURPOSE, associated=_aad(row.user_id, row.channel)
    )
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def read(db: Session, box: SecretBox, user_id: uuid.UUID, channel: str) -> dict[str, Any] | None:
    row = get_row(db, user_id, channel)
    return load(box, row) if row else None


def save(
    db: Session,
    box: SecretBox,
    user_id: uuid.UUID,
    channel: str,
    config: dict[str, Any],
    *,
    verified_at: datetime | None,
) -> NotificationTarget:
    sealed = box.seal(json.dumps(config).encode(), purpose=PURPOSE, associated=_aad(user_id, channel))
    row = get_row(db, user_id, channel)
    if row is None:
        row = NotificationTarget(id=uuid7(), user_id=user_id, channel=channel, target_enc=b"", key_id="")
        db.add(row)
    row.target_enc, row.key_id, row.verified_at = sealed.ciphertext, sealed.key_id, verified_at
    db.flush()
    return row


def remove(db: Session, user_id: uuid.UUID, channel: str) -> bool:
    row = get_row(db, user_id, channel)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True


def verified_channels(db: Session, user_id: uuid.UUID) -> set[str]:
    return set(
        db.scalars(
            select(NotificationTarget.channel).where(
                NotificationTarget.user_id == user_id, NotificationTarget.verified_at.is_not(None)
            )
        )
    )
