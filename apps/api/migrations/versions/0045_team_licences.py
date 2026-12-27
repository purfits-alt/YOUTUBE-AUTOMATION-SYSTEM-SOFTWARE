"""Admin key and PC licences (Phase 15T step T2, ADR-0055).

- ``team_admin_key``: the Admin PC's Ed25519 signing key (single row); the private half is sealed with
  the master key, so every backup carries it and the key file opens it on a new PC.
- ``licences``: every licence the Admin signed (one person, one PC, a role, optional expiry).
- ``installed_licence``: on a worker PC (Team edition), the licence that opens it and the Admin's
  public key, pinned at the first activation.

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS team_admin_key (
          id smallint PRIMARY KEY CHECK (id = 1),
          public_key bytea NOT NULL,
          private_key_enc bytea NOT NULL,
          key_id text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS licences (
          id uuid PRIMARY KEY,
          user_id uuid NOT NULL REFERENCES users,
          machine_id text NOT NULL,
          role text NOT NULL CHECK (role IN ('EDITOR','AUTHOR','SUBSCRIBER')),
          channels jsonb NOT NULL DEFAULT '[]',
          issued_by uuid NULL REFERENCES users,
          issued_at timestamptz NOT NULL DEFAULT now(),
          expires_at timestamptz NULL,
          revoked_at timestamptz NULL,
          revoked_by uuid NULL REFERENCES users
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS licences_user_id_idx ON licences (user_id) WHERE revoked_at IS NULL"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS installed_licence (
          id smallint PRIMARY KEY CHECK (id = 1),
          token text NOT NULL,
          licence_id uuid NOT NULL,
          user_id uuid NOT NULL REFERENCES users,
          admin_public_key bytea NOT NULL,
          installed_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS installed_licence")
    op.execute("DROP TABLE IF EXISTS licences")
    op.execute("DROP TABLE IF EXISTS team_admin_key")
