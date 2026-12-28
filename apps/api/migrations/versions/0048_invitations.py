"""Invitations by e-mail (Phase 15T T3, ADR-0055).

``invitations``: on an Admin PC, a one-time code for one team member, valid 7 days. The code is
sealed with the master key (so the invitation e-mail can be sent, or the code shown, later) and its
SHA-256 is kept to find the invitation from the reply code the member's PC makes. Accepting the reply
code signs that member's PC licence and uses the invitation up.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0048"
down_revision: str | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS invitations (
          id uuid PRIMARY KEY,
          user_id uuid NOT NULL REFERENCES users,
          code_hash text NOT NULL UNIQUE,
          code_enc bytea NOT NULL,
          key_id text NOT NULL,
          licence_days int NULL,
          created_by uuid NULL REFERENCES users,
          created_at timestamptz NOT NULL DEFAULT now(),
          expires_at timestamptz NOT NULL,
          sent_at timestamptz NULL,
          accepted_at timestamptz NULL,
          pc_name text NULL,
          licence_id uuid NULL REFERENCES licences,
          cancelled_at timestamptz NULL,
          cancelled_by uuid NULL REFERENCES users
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS invitations_user_idx ON invitations (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS invitations")
