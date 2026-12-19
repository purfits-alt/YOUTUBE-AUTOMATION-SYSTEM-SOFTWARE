"""A quota row for the YouTube Analytics API (Phase 13 step A, ADR-0047).

Google's YouTube Analytics pages (reports.query, metrics, channel reports; read 2026-12-19) state
no per-call cost or daily limit. TubeForge therefore keeps its own cap: 1 unit per
``reports.query`` and at most 1,000 calls a day per Cloud project, far above what the daily fetch
needs (about 3 calls per channel, 30 on a channel's first fetch). It is TubeForge's limit, not
Google's. A row the owner already entered for ANALYTICS is kept.

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-19
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO quota_config (gcp_project, bucket, daily_limit, reserve_pct, research_share_pct,"
        " method_costs, verified_at, source_url) VALUES ('default', 'ANALYTICS', 1000, 10, 30,"
        " '{\"youtubeAnalytics.reports.query\": 1}'::jsonb, DATE '2026-12-19',"
        " 'https://developers.google.com/youtube/analytics/reference/reports/query')"
        " ON CONFLICT (gcp_project, bucket) DO NOTHING"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM quota_config WHERE gcp_project = 'default' AND bucket = 'ANALYTICS'"
        " AND verified_at = DATE '2026-12-19'"
    )
