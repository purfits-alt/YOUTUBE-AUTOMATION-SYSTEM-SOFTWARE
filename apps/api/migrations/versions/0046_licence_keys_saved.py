"""Licences keep their full key on the Admin PC (Phase 15T T2, owner 2026-12-27).

The owner asked to see every person's authorization key again at any time in Settings › Users.
``licences.token_enc`` holds the full licence text, sealed with the master key (like the Admin key),
so it stays readable only on the Admin PC or with its key file. Licences made before this have none.

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE licences ADD COLUMN IF NOT EXISTS token_enc bytea NULL")
    op.execute("ALTER TABLE licences ADD COLUMN IF NOT EXISTS key_id text NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE licences DROP COLUMN IF EXISTS key_id")
    op.execute("ALTER TABLE licences DROP COLUMN IF EXISTS token_enc")
