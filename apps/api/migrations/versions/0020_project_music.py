"""Phase 8 step D: background music chosen for a video (``video_projects.music``: asset id + volume).

Added only where missing: databases built after this change get it from schema_v1.sql (0002).

Revision ID: 0020
Revises: 0019
Create Date: 2026-11-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE video_projects ADD COLUMN IF NOT EXISTS music jsonb NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE video_projects DROP COLUMN IF EXISTS music")
