"""Backups record their extra copy (Settings › Backups › extra-copy folder, ADR-0054 amendment).

- ``copy_path``: where the checked extra copy went (for example on an external drive), if made.
- ``copy_error``: why it was not made (drive not connected, no space, ...), shown next to the backup.

The folders themselves live in ``system_settings.settings`` (``backup_folder``, ``backup_copy_folder``).

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-26
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Safe on a database built from the current schema_v1.sql (which already has these columns).
    op.execute("ALTER TABLE backups ADD COLUMN IF NOT EXISTS copy_path text NULL")
    op.execute("ALTER TABLE backups ADD COLUMN IF NOT EXISTS copy_error text NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE backups DROP COLUMN IF EXISTS copy_error")
    op.execute("ALTER TABLE backups DROP COLUMN IF EXISTS copy_path")
