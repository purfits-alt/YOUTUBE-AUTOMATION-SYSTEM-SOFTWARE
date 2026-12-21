"""Notification dispatch (Phase 14 step A, ADR-0051).

- ``notification_preferences.channel`` also allows ``SEMRS``: the owner-approved, send-only push to
  the SEMRS push notification module at cs.semrs.com (ADR-0051).
- ``notification_deliveries (state, next_attempt_at)``: the dispatcher's "what is due now" index.

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-21
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECK = "notification_preferences_channel_check"


def _channels(values: str) -> None:
    op.execute(f"ALTER TABLE notification_preferences DROP CONSTRAINT IF EXISTS {CHECK}")
    op.execute(f"ALTER TABLE notification_preferences ADD CONSTRAINT {CHECK} CHECK (channel IN ({values}))")


def upgrade() -> None:
    _channels("'IN_APP','TELEGRAM','EMAIL','WHATSAPP','SEMRS'")
    op.execute(
        "CREATE INDEX IF NOT EXISTS notification_deliveries_due_idx"
        " ON notification_deliveries (state, next_attempt_at)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS notification_deliveries_due_idx")
    op.execute("DELETE FROM notification_preferences WHERE channel = 'SEMRS'")
    _channels("'IN_APP','TELEGRAM','EMAIL','WHATSAPP'")
