"""Thumbnails (Phase 10 step A, THUMBNAIL_SEO_SPEC §1).

``thumbnails`` gains ``batch`` (one Generate press) and ``design`` (where the variant came from: A18,
code, the owner's own file or an edited text; its layout, base frame and honesty note). A18 Thumbnail
Design prompt v1.1 is the catalogue version already, so no prompt change is needed here.

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-11
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADD = [
    "ALTER TABLE thumbnails ADD COLUMN IF NOT EXISTS batch int NOT NULL DEFAULT 1",
    "ALTER TABLE thumbnails ADD COLUMN IF NOT EXISTS design jsonb NOT NULL DEFAULT '{}'",
]
DROP = [
    "ALTER TABLE thumbnails DROP COLUMN IF EXISTS design",
    "ALTER TABLE thumbnails DROP COLUMN IF EXISTS batch",
]


def upgrade() -> None:
    for sql in ADD:
        op.execute(sql)


def downgrade() -> None:
    for sql in DROP:
        op.execute(sql)
