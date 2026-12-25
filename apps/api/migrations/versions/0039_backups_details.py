"""Backups record their label, the master-key fingerprint and the last restore-test result (ADR-0054).

``backups`` exists since 0002 (DATABASE_SCHEMA §15). Phase 15 step A adds:

- ``label``: DAILY, MANUAL, BEFORE_RESTORE or KEY_EXPORT (only DAILY files are pruned: 14 daily + 8 weekly).
- ``key_fingerprint``: a short hash of the master key the dump's secrets were sealed with, so a key
  file can be matched to a backup without opening anything.
- ``restore_test``: the last restore test's checks (no secret material).

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-25
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Safe on a database built from the current schema_v1.sql (which already has these columns).
    op.execute("ALTER TABLE backups ADD COLUMN IF NOT EXISTS label text NOT NULL DEFAULT 'MANUAL'")
    op.execute("ALTER TABLE backups ADD COLUMN IF NOT EXISTS key_fingerprint text NULL")
    op.execute("ALTER TABLE backups ADD COLUMN IF NOT EXISTS restore_test jsonb NULL")
    op.execute("CREATE INDEX IF NOT EXISTS backups_started ON backups (started_at DESC)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS backups_started")
    op.execute("ALTER TABLE backups DROP COLUMN IF EXISTS restore_test")
    op.execute("ALTER TABLE backups DROP COLUMN IF EXISTS key_fingerprint")
    op.execute("ALTER TABLE backups DROP COLUMN IF EXISTS label")
