"""The Team hub over Tailscale (Phase 15T T4, ADR-0055).

Admin PC:
- ``system_settings.hub_enabled`` / ``hub_address``: the hub answers team member PCs on this PC's
  Tailscale address only (port 8766).
- ``licences.pc_public_key`` / ``last_seen_at`` / ``last_version`` / ``last_report``: the key the
  member's PC signs its check-ins with, and what its last check-in said.
- ``invitations.reply_at`` / ``reply_pc_code`` / ``reply_pc_key``: a reply that came through the hub,
  waiting for the Admin's press.

Team member PC:
- ``team_pc_key``: this PC's own Ed25519 key (private half sealed with the master key).
- ``hub_join``: an invitation sent to the hub, waiting for the licence.
- ``installed_licence.hub`` / ``last_checkin_at`` / ``last_ok_at`` / ``checkin_problem`` / ``revoked_at``.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS hub_enabled boolean NOT NULL DEFAULT false"
    )
    op.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS hub_address text NULL")
    for column, kind in (
        ("pc_public_key", "bytea"),
        ("last_seen_at", "timestamptz"),
        ("last_version", "text"),
        ("last_report", "jsonb"),
    ):
        op.execute(f"ALTER TABLE licences ADD COLUMN IF NOT EXISTS {column} {kind} NULL")
    for column, kind in (("reply_at", "timestamptz"), ("reply_pc_code", "text"), ("reply_pc_key", "bytea")):
        op.execute(f"ALTER TABLE invitations ADD COLUMN IF NOT EXISTS {column} {kind} NULL")
    for column, kind in (
        ("hub", "text"),
        ("last_checkin_at", "timestamptz"),
        ("last_ok_at", "timestamptz"),
        ("checkin_problem", "text"),
        ("revoked_at", "timestamptz"),
    ):
        op.execute(f"ALTER TABLE installed_licence ADD COLUMN IF NOT EXISTS {column} {kind} NULL")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS team_pc_key (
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
        CREATE TABLE IF NOT EXISTS hub_join (
          id smallint PRIMARY KEY CHECK (id = 1),
          hub text NOT NULL,
          code_enc bytea NOT NULL,
          key_id text NOT NULL,
          sent_at timestamptz NOT NULL DEFAULT now(),
          last_poll_at timestamptz NULL,
          status text NOT NULL DEFAULT 'WAITING',
          problem text NULL,
          licence text NULL
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS hub_join")
    op.execute("DROP TABLE IF EXISTS team_pc_key")
    for column in ("revoked_at", "checkin_problem", "last_ok_at", "last_checkin_at", "hub"):
        op.execute(f"ALTER TABLE installed_licence DROP COLUMN IF EXISTS {column}")
    for column in ("reply_pc_key", "reply_pc_code", "reply_at"):
        op.execute(f"ALTER TABLE invitations DROP COLUMN IF EXISTS {column}")
    for column in ("last_report", "last_version", "last_seen_at", "pc_public_key"):
        op.execute(f"ALTER TABLE licences DROP COLUMN IF EXISTS {column}")
    op.execute("ALTER TABLE system_settings DROP COLUMN IF EXISTS hub_address")
    op.execute("ALTER TABLE system_settings DROP COLUMN IF EXISTS hub_enabled")
