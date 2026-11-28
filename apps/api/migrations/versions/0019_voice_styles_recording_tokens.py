"""Phase 8 step D: narration style per channel and single-use recording tokens (ADR-0019).

- ``voice_configurations.style``: an optional narration style preset (e.g. NATURE_DOCUMENTARY).
- ``recording_tokens``: a voice-profile sample or consent can only be uploaded with a token the
  Voiceover Studio's live recorder received a moment before (single use, 10 minutes). Only the
  token's sha256 is stored; the consent's one-time code is kept with it.
- ``job_progress.entity_type`` also allows ``voice_profile`` (checking the consent).

Added only where missing: databases built after this change get them from schema_v1.sql (0002).

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE voice_configurations ADD COLUMN IF NOT EXISTS style text NULL")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS recording_tokens (
          id uuid PRIMARY KEY,
          voice_profile_id uuid NOT NULL REFERENCES voice_profiles,
          purpose text NOT NULL CHECK (purpose IN ('SAMPLE','CONSENT')),
          token_sha256 char(64) NOT NULL UNIQUE,
          prompt_text text NOT NULL,
          one_time_code char(8) NULL,
          expires_at timestamptz NOT NULL,
          used_at timestamptz NULL,
          created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )

    _job_entities(
        "'video_project','channel','niche_report','niche_candidate','script_version','scene','voice_profile'"
    )


def _job_entities(values: str) -> None:
    op.execute("ALTER TABLE job_progress DROP CONSTRAINT IF EXISTS job_progress_entity_type_check")
    check = f"CHECK (entity_type IN ({values}))"
    op.execute(f"ALTER TABLE job_progress ADD CONSTRAINT job_progress_entity_type_check {check}")


def downgrade() -> None:
    op.execute("DELETE FROM job_progress WHERE entity_type = 'voice_profile'")
    _job_entities("'video_project','channel','niche_report','niche_candidate','script_version','scene'")
    op.execute("DROP TABLE IF EXISTS recording_tokens")
    op.execute("ALTER TABLE voice_configurations DROP COLUMN IF EXISTS style")
