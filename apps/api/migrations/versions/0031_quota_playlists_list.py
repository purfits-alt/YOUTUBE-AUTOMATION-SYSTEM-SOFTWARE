"""Quota cost of ``playlists.list`` (Phase 12 step B: the Approval Center lists the channel's playlists).

Verified on 2026-12-13 against Google's quota calculator: ``playlists.list`` costs 1 unit (DEFAULT
bucket). Added to every DEFAULT row, so a Cloud project with its own rows gets it too.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-13
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE quota_config SET method_costs = method_costs || '{\"playlists.list\": 1}'::jsonb"
        " WHERE bucket = 'DEFAULT'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE quota_config SET method_costs = method_costs - 'playlists.list' WHERE bucket = 'DEFAULT'"
    )
