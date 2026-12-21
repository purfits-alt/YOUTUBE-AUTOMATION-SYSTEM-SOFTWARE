"""Comment moderation assistant (Phase 13 step D, ADR-0049).

- ``channels.comment_assistant_enabled``: A28 is off until the owner switches it on per channel.
- ``comment_suggestions``: A28's classification and reason, the action the owner approved, and
  YouTube's answer. Rows expire 30 days after the fetch (index on ``expires_at`` for the purge).
- Quota: ``comments.setModerationStatus`` costs 50 units (DEFAULT bucket; verified 2026-12-20 on
  Google's quota calculator). ``commentThreads.list`` (1) and ``comments.insert`` (50) are seeded
  since 0004.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-20
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = (
    ("youtube_video_id", "text NULL"),
    (
        "comment_kind",
        "text NULL CHECK (comment_kind IN ('QUESTION','PRAISE','CRITICISM','SPAM','ABUSE','OTHER'))",
    ),
    ("reason", "text NULL"),
    ("executed_action", "text NULL CHECK (executed_action IN ('REPLY','HOLD_FOR_REVIEW','MARK_SPAM'))"),
    ("executed_reply", "text NULL"),
    ("youtube_reply_id", "text NULL"),
    ("last_error", "text NULL"),
    ("agent_run_id", "uuid NULL REFERENCES agent_runs"),
)


def upgrade() -> None:
    op.execute(
        "ALTER TABLE channels ADD COLUMN IF NOT EXISTS comment_assistant_enabled"
        " boolean NOT NULL DEFAULT false"
    )
    for name, ddl in COLUMNS:
        op.execute(f"ALTER TABLE comment_suggestions ADD COLUMN IF NOT EXISTS {name} {ddl}")
    op.execute(
        "CREATE INDEX IF NOT EXISTS comment_suggestions_expires_at_idx ON comment_suggestions (expires_at)"
    )
    op.execute(
        "UPDATE quota_config SET method_costs = method_costs"
        " || '{\"comments.setModerationStatus\": 50}'::jsonb WHERE bucket = 'DEFAULT'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE quota_config SET method_costs = method_costs - 'comments.setModerationStatus'"
        " WHERE bucket = 'DEFAULT'"
    )
    op.execute("DROP INDEX IF EXISTS comment_suggestions_expires_at_idx")
    for name, _ddl in reversed(COLUMNS):
        op.execute(f"ALTER TABLE comment_suggestions DROP COLUMN IF EXISTS {name}")
    op.execute("ALTER TABLE channels DROP COLUMN IF EXISTS comment_assistant_enabled")
