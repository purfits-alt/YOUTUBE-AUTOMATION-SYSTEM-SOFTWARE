"""Caption tracks (Phase 10 step C, A20).

``caption_tracks`` keeps one row per project and language (the newest file). It gains ``version``
(+1 for every new file), ``render_job_id`` (the final video the captions were timed on), ``notes``
(the voice's speech spans per narration clip, used to re-check the owner's edits without FFmpeg; the
rule check; earlier files) and ``updated_at``.

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-11
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADD = [
    "ALTER TABLE caption_tracks ADD COLUMN IF NOT EXISTS version integer NOT NULL DEFAULT 1",
    "ALTER TABLE caption_tracks ADD COLUMN IF NOT EXISTS render_job_id uuid NULL",
    "ALTER TABLE caption_tracks ADD COLUMN IF NOT EXISTS notes jsonb NOT NULL DEFAULT '{}'",
    "ALTER TABLE caption_tracks ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now()",
]
DROP = [
    "ALTER TABLE caption_tracks DROP COLUMN IF EXISTS updated_at",
    "ALTER TABLE caption_tracks DROP COLUMN IF EXISTS notes",
    "ALTER TABLE caption_tracks DROP COLUMN IF EXISTS render_job_id",
    "ALTER TABLE caption_tracks DROP COLUMN IF EXISTS version",
]


def upgrade() -> None:
    for sql in ADD:
        op.execute(sql)


def downgrade() -> None:
    for sql in DROP:
        op.execute(sql)
