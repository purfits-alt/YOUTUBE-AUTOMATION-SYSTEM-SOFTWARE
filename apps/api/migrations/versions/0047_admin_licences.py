"""New Admin PCs (C3) and their own name and logo (Phase 15T T2c, owner decision D-18, ADR-0055).

- ``admin_licences``: on the owner's Admin PC (C1), every Admin licence the owner made for a new,
  separate Admin PC (a white-label customer or the owner's second business). Always with an end date;
  the full licence text sealed with the master key, so it can be shown again.
- ``installed_admin_licence``: on a new Admin PC (C3), the Admin licence that opens it.
- ``system_settings.brand_name`` / ``brand_logo`` / ``brand_logo_type``: the name and logo the
  dashboard shows instead of "TubeForge" (set on a C3; its team member PCs get them in their licence).

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS admin_licences (
          id uuid PRIMARY KEY,
          email text NOT NULL,
          display_name text NOT NULL,
          brand_name text NULL,
          machine_id text NOT NULL,
          issued_by uuid NULL REFERENCES users,
          issued_at timestamptz NOT NULL DEFAULT now(),
          expires_at timestamptz NOT NULL,
          revoked_at timestamptz NULL,
          revoked_by uuid NULL REFERENCES users,
          token_enc bytea NOT NULL,
          key_id text NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS admin_licences_email_idx ON admin_licences (email)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS installed_admin_licence (
          id smallint PRIMARY KEY CHECK (id = 1),
          token text NOT NULL,
          licence_id uuid NOT NULL,
          email text NOT NULL,
          installed_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS brand_name text NULL")
    op.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS brand_logo bytea NULL")
    op.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS brand_logo_type text NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE system_settings DROP COLUMN IF EXISTS brand_logo_type")
    op.execute("ALTER TABLE system_settings DROP COLUMN IF EXISTS brand_logo")
    op.execute("ALTER TABLE system_settings DROP COLUMN IF EXISTS brand_name")
    op.execute("DROP TABLE IF EXISTS installed_admin_licence")
    op.execute("DROP TABLE IF EXISTS admin_licences")
