"""Old renders can be deleted (owner, 2026-12-27): ``render_jobs.deleted_at``.

A deleted render's video file is removed from disk and the render is hidden from the lists; the row
stays for the history (audit log, quality reports). The project's final video can never be deleted.

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Safe on a database built from the current schema_v1.sql (which already has the column).
    op.execute("ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS deleted_at timestamptz NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE render_jobs DROP COLUMN IF EXISTS deleted_at")
