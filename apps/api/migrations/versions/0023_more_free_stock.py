"""More free stock sources (owner request 2026-11-29, ADR-0037), all off until switched on.

Pexels has paused new API keys, so the owner asked for more free sites. Terms checked 2026-11-29:
- ``unsplash:stock``: Unsplash License (commercial use, credit not required); API guidelines: credit
  photographer and Unsplash, use the API's image URLs, call ``download_location`` when a photo is
  used; Demo limit 50 requests per hour. Needs the owner's free key.
- ``wikimedia:stock``: Wikimedia Commons, per-file licences; only public domain, CC0 and CC BY used.
- ``nasa:stock``: NASA Image and Video Library; NASA media generally not copyrighted; items marked as
  third-party are skipped; no NASA logos or endorsement.
- ``openverse:stock``: openly licensed images; only CC0, Public Domain Mark and CC BY used.

Revision ID: 0023
Revises: 0022
Create Date: 2026-11-29
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NS = uuid.UUID("5d1e1c3a-6a0e-4a4b-9f3e-6c1b2e7d9a10")
ROWS: list[tuple[str, str, str, str, str, str, str]] = [
    (
        "unsplash:stock", "Unsplash License (free, commercial use; credit appreciated)", "https://unsplash.com/license",
        "YES", '{"requests_per_hour": 50, "cache_hours": 24}', "https://help.unsplash.com/en/articles/2511245-unsplash-api-guidelines",
        "Photos only. Off until you add your free key (unsplash.com/developers) and switch it on.",
    ),
    (
        "wikimedia:stock", "Per file: public domain, CC0 or CC BY (others skipped)",
        "https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia", "WITH_ATTRIBUTION",
        '{"cache_hours": 24}', "https://commons.wikimedia.org/w/api.php",
        "Photos and WebM videos, no key needed. CC BY files need their credit line (recorded with the file).",
    ),
    (
        "nasa:stock", "NASA media (generally not copyrighted in the US); no logos or endorsement",
        "https://www.nasa.gov/nasa-brand-center/images-and-media/", "YES", '{"cache_hours": 24}',
        "https://images.nasa.gov/docs/images.nasa.gov_api_docs.pdf",
        "Space and science photos and videos, no key needed. Items marked as someone else's are skipped.",
    ),
    (
        "openverse:stock", "Per image: CC0, Public Domain Mark or CC BY (others skipped)",
        "https://creativecommons.org/licenses/", "WITH_ATTRIBUTION", '{"cache_hours": 24}',
        "https://docs.openverse.org/terms_of_service.html",
        "Openly licensed photos, no key needed. Check the source page: licences are sometimes mislabelled.",
    ),
]  # fmt: skip
LIMITS = [("unsplash:stock", "DAY", 1000)]


def upgrade() -> None:
    for code, lic, lic_url, commercial, limits, url, notes in ROWS:
        op.execute(
            sa.text(
                "INSERT INTO provider_registry (code, capability, tier, enabled, paid_activation_step,"
                " licence, licence_url, commercial_use, data_use_training, languages, limits,"
                " verified_at, verified_url, notes)"
                " VALUES (:code, 'STOCK', 'F', false, 0, :lic, :lic_url, :commercial, false, '{}',"
                " CAST(:limits AS jsonb), DATE '2026-11-29', :url, :notes) ON CONFLICT (code) DO NOTHING"
            ).bindparams(
                code=code,
                lic=lic,
                lic_url=lic_url,
                commercial=commercial,
                limits=limits,
                url=url,
                notes=notes,
            )
        )
    for code, period, value in LIMITS:
        op.execute(
            sa.text(
                "INSERT INTO usage_limits (id, provider_code, scope, scope_ref, metric, period, limit_value,"
                " reset_tz) VALUES (:id, :code, 'GLOBAL', NULL, 'REQUESTS', :period, :value, 'UTC')"
                " ON CONFLICT DO NOTHING"
            ).bindparams(
                id=uuid.uuid5(NS, f"{code}:REQUESTS:{period}"), code=code, period=period, value=value
            )
        )


def downgrade() -> None:
    codes = [r[0] for r in ROWS]
    for table, column in (
        ("usage_limits", "provider_code"),
        ("provider_credentials", "provider_code"),
        ("provider_registry", "code"),
    ):
        stmt = sa.text(f"DELETE FROM {table} WHERE {column} IN :codes")  # noqa: S608 - fixed names
        op.execute(stmt.bindparams(sa.bindparam("codes", value=codes, expanding=True)))
