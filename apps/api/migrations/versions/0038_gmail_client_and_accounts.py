"""Gmail alerts get their own Google OAuth client and several Gmail accounts (ADR-0053).

YouTube's sign-in (``oauth_clients``, ``oauth_connections``) is not touched.

- ``gmail_clients``: the Google OAuth client used only for Gmail alerts (project chosen by the
  owner), secret encrypted; exactly one is active.
- ``gmail_accounts``: each connected Gmail account with its own encrypted refresh token, the
  Gmail client it was made with, its status and whether it is the sender for e-mail alerts.
  A token made with another client is not used ("Reconnect required") and is kept.

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-25
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Safe on a database built from the current schema_v1.sql (which already has all of this).
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS gmail_clients (
          id uuid PRIMARY KEY, client_id text NOT NULL, client_secret_enc bytea NULL, key_id text NULL,
          gcp_project_id text NULL,
          publishing_status text NOT NULL DEFAULT 'TESTING'
            CHECK (publishing_status IN ('TESTING','IN_PRODUCTION')),
          active boolean NOT NULL DEFAULT false,
          created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS gmail_clients_one_active ON gmail_clients (active) WHERE active"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS gmail_accounts (
          id uuid PRIMARY KEY,
          user_id uuid NOT NULL REFERENCES users,
          email text NOT NULL,
          gmail_client_id uuid NOT NULL REFERENCES gmail_clients,
          refresh_token_enc bytea NOT NULL, key_id text NOT NULL,
          status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','NEEDS_REAUTH','INACTIVE')),
          is_sender boolean NOT NULL DEFAULT false,
          last_problem text NULL,
          connected_at timestamptz NOT NULL DEFAULT now(),
          verified_at timestamptz NULL,
          updated_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE (user_id, email)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS gmail_accounts_one_sender"
        " ON gmail_accounts (user_id) WHERE is_sender"
    )
    for table in ("gmail_clients", "gmail_accounts"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_updated_at ON {table}")
        op.execute(
            f"CREATE TRIGGER {table}_updated_at BEFORE UPDATE ON {table}"
            " FOR EACH ROW EXECUTE FUNCTION tf_set_updated_at()"
        )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS gmail_accounts")
    op.execute("DROP TABLE IF EXISTS gmail_clients")
