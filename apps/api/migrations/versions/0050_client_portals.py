"""Client portals and earnings (Phase 15T T5, ADR-0055, TEAM_ROLES_PLAN §5).

Admin PC:
- ``channel_requests``: a team member's channel sent for approval through the hub (PENDING,
  APPROVED, REJECTED or REMOVED), the owner's "I am an Owner" tick, and the Admin PC's own channel row
  once the owner connected it with their own YouTube sign-in.

Team member PC:
- ``channels.portal_status`` / ``portal_sent_at`` / ``portal_problem``: where the channel stands in
  the client portal. On a member PC only an APPROVED channel can upload.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    columns = (("portal_status", "text"), ("portal_sent_at", "timestamptz"), ("portal_problem", "text"))
    for column, kind in columns:
        op.execute(f"ALTER TABLE channels ADD COLUMN IF NOT EXISTS {column} {kind} NULL")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS channel_requests (
          id uuid PRIMARY KEY,
          user_id uuid NOT NULL REFERENCES users(id),
          licence_id uuid NOT NULL REFERENCES licences(id),
          youtube_channel_id text NOT NULL,
          title text NOT NULL,
          handle text NULL,
          status text NOT NULL DEFAULT 'PENDING'
            CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'REMOVED')),
          owner_confirmed boolean NOT NULL DEFAULT false,
          channel_id uuid NULL REFERENCES channels(id),
          requested_at timestamptz NOT NULL DEFAULT now(),
          decided_at timestamptz NULL,
          decided_by uuid NULL REFERENCES users(id),
          note text NULL,
          UNIQUE (user_id, youtube_channel_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS channel_requests_status ON channel_requests (status)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS channel_requests")
    for column in ("portal_problem", "portal_sent_at", "portal_status"):
        op.execute(f"ALTER TABLE channels DROP COLUMN IF EXISTS {column}")
