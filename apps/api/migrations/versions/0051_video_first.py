"""Do this video first (owner request 2027-01-02).

- ``video_projects.first_at``: when the owner pressed *Do this video first*; NULL = the normal order.
  At most one video is first. Its waiting jobs (voice-over, cut, renders, thumbnails, captions) get a
  higher Procrastinate priority, so the heavy worker takes them next; it still makes one at a time.

Revision ID: 0051
Revises: 0050
Create Date: 2027-01-02
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE video_projects ADD COLUMN IF NOT EXISTS first_at timestamptz NULL")


def downgrade() -> None:
    op.execute("UPDATE procrastinate_jobs SET priority = 0 WHERE status = 'todo' AND priority > 0")
    op.execute("ALTER TABLE video_projects DROP COLUMN IF EXISTS first_at")
