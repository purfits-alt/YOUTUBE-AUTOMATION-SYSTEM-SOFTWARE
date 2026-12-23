"""Gmail sign-in for notification e-mail (ADR-0052).

``oauth_pending_flows`` also holds the short-lived sign-in for "Allow Gmail" in the Notification
Center: ``purpose`` says which flow it is, ``user_id`` is the owner who started it, and
``channel_id`` is only needed for YouTube sign-ins.

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Safe to run on a database built from the current schema_v1.sql (which already has these).
    op.execute(
        "ALTER TABLE oauth_pending_flows"
        " ADD COLUMN IF NOT EXISTS purpose text NOT NULL DEFAULT 'YOUTUBE'"
        " CHECK (purpose IN ('YOUTUBE','NOTIFY_GMAIL')),"
        " ADD COLUMN IF NOT EXISTS user_id uuid NULL REFERENCES users,"
        " ALTER COLUMN channel_id DROP NOT NULL"
    )
    op.execute("ALTER TABLE oauth_pending_flows DROP CONSTRAINT IF EXISTS oauth_pending_flows_target_check")
    op.execute(
        "ALTER TABLE oauth_pending_flows ADD CONSTRAINT oauth_pending_flows_target_check"
        " CHECK ((purpose = 'YOUTUBE' AND channel_id IS NOT NULL)"
        " OR (purpose = 'NOTIFY_GMAIL' AND user_id IS NOT NULL))"
    )


def downgrade() -> None:
    op.execute("DELETE FROM oauth_pending_flows WHERE purpose <> 'YOUTUBE'")
    op.execute("ALTER TABLE oauth_pending_flows DROP CONSTRAINT IF EXISTS oauth_pending_flows_target_check")
    op.execute(
        "ALTER TABLE oauth_pending_flows DROP COLUMN IF EXISTS purpose, DROP COLUMN IF EXISTS user_id,"
        " ALTER COLUMN channel_id SET NOT NULL"
    )
