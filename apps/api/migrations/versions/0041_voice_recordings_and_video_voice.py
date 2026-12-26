"""My voice: recordings remember their session; a video can use your cloned voice (owner, 2026-12-26).

- ``recording_tokens.asset_id``: the recording made with that single-use token, so the owner can
  listen to their samples and consent recordings, and deleting the profile removes every one.
- ``voice_profiles.preview_asset_id``: the latest "hear my cloned voice" sample (encrypted, never rendered).
- ``video_projects.voice``: this video's own narration voice, e.g.
  ``{"source": "OWNER_CLONE", "voice_profile_id": …}``; NULL = the channel's voice.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-26
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Safe on a database built from the current schema_v1.sql (which already has these columns).
    op.execute("ALTER TABLE recording_tokens ADD COLUMN IF NOT EXISTS asset_id uuid NULL")
    # Consent recordings made before this change: link each to its token (the owner's sealed recording
    # stored within two minutes of the token's use, not one of the profile's samples).
    op.execute("""
        UPDATE recording_tokens t SET asset_id = (
            SELECT a.id FROM media_assets a JOIN voice_profiles p ON p.id = t.voice_profile_id
            WHERE a.kind = 'VOICE_SAMPLE' AND a.created_by_id = p.owner_user_id::text
              AND NOT (a.id = ANY (p.sample_asset_ids))
              AND abs(extract(epoch FROM a.created_at - t.used_at)) < 120
            ORDER BY abs(extract(epoch FROM a.created_at - t.used_at)) LIMIT 1)
        WHERE t.purpose = 'CONSENT' AND t.used_at IS NOT NULL AND t.asset_id IS NULL
    """)
    op.execute("ALTER TABLE voice_profiles ADD COLUMN IF NOT EXISTS preview_asset_id uuid NULL")
    op.execute("ALTER TABLE video_projects ADD COLUMN IF NOT EXISTS voice jsonb NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE video_projects DROP COLUMN IF EXISTS voice")
    op.execute("ALTER TABLE voice_profiles DROP COLUMN IF EXISTS preview_asset_id")
    op.execute("ALTER TABLE recording_tokens DROP COLUMN IF EXISTS asset_id")
