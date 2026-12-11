"""SEO packages (Phase 10 step B, THUMBNAIL_SEO_SPEC §2–3).

``seo_packages`` gains who made each version (``created_by_type`` AGENT or OWNER, ``created_by_id``)
and ``notes`` (what code dropped from A19's answer, A19's category and made-for-kids hints, the
final video's length the chapters were checked against). ``misleading_check`` holds the rule check
of that version. ``disclosure_assessments`` is used as it is.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-11
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADD = [
    "ALTER TABLE seo_packages ADD COLUMN IF NOT EXISTS created_by_type text NOT NULL DEFAULT 'AGENT'",
    "ALTER TABLE seo_packages ADD COLUMN IF NOT EXISTS created_by_id text NOT NULL DEFAULT ''",
    "ALTER TABLE seo_packages ADD COLUMN IF NOT EXISTS notes jsonb NOT NULL DEFAULT '{}'",
]
DROP = [
    "ALTER TABLE seo_packages DROP COLUMN IF EXISTS notes",
    "ALTER TABLE seo_packages DROP COLUMN IF EXISTS created_by_id",
    "ALTER TABLE seo_packages DROP COLUMN IF EXISTS created_by_type",
]


def upgrade() -> None:
    for sql in ADD:
        op.execute(sql)


def downgrade() -> None:
    for sql in DROP:
        op.execute(sql)
