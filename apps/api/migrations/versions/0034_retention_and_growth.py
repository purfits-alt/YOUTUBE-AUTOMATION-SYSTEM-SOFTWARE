"""Phase 13 step C: audience retention and growth suggestions (ADR-0048).

- ``video_retention``: the audience-retention curve of each of the owner's own TubeForge videos
  (YouTube Analytics ``elapsedVideoTimeRatio``), refreshed weekly, deleted with the video (DP-3).
- ``growth_suggestions`` gains ``experiment``, ``idea`` (A27's idea for a TOPIC suggestion) and
  ``idea_id`` (the idea created when the owner accepts it).

Added only where missing: databases built after this change already get them from schema_v1.sql (0002).

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-19
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS video_retention (
          id uuid PRIMARY KEY,
          channel_id uuid NOT NULL REFERENCES channels,
          youtube_video_id text NOT NULL,
          through_date date NOT NULL,
          curve jsonb NOT NULL,
          fetched_at timestamptz NOT NULL,
          UNIQUE (channel_id, youtube_video_id)
        )
        """
    )
    op.execute("ALTER TABLE growth_suggestions ADD COLUMN IF NOT EXISTS experiment text NULL")
    op.execute("ALTER TABLE growth_suggestions ADD COLUMN IF NOT EXISTS idea jsonb NULL")
    op.execute(
        "ALTER TABLE growth_suggestions ADD COLUMN IF NOT EXISTS idea_id uuid NULL REFERENCES video_ideas"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS growth_suggestions_channel_id_state_idx"
        " ON growth_suggestions (channel_id, state)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS growth_suggestions_channel_id_state_idx")
    op.execute("ALTER TABLE growth_suggestions DROP COLUMN IF EXISTS idea_id")
    op.execute("ALTER TABLE growth_suggestions DROP COLUMN IF EXISTS idea")
    op.execute("ALTER TABLE growth_suggestions DROP COLUMN IF EXISTS experiment")
    op.execute("DROP TABLE IF EXISTS video_retention")
