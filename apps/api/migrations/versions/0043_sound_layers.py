"""Sound library layers (Phase 15S, owner request 2026-12-26).

- ``video_projects.ambience``: this video's nature/ambience layers, each
  ``{asset_id, volume_db, scene_ids}`` (``scene_ids`` null = the whole video), all ducked under the
  narration with the music bed.
- ``channels.sound_style``: the channel's sound style ``{mood, ambience: [sound ids], scene_sounds}``,
  used to choose the music and the ambience automatically (step S4); the owner can change it.

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Safe on a database built from the current schema_v1.sql (which already has the columns).
    op.execute("ALTER TABLE video_projects ADD COLUMN IF NOT EXISTS ambience jsonb NULL")
    op.execute("ALTER TABLE channels ADD COLUMN IF NOT EXISTS sound_style jsonb NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE channels DROP COLUMN IF EXISTS sound_style")
    op.execute("ALTER TABLE video_projects DROP COLUMN IF EXISTS ambience")
