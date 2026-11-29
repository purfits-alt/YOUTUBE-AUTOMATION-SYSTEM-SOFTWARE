"""Phase 8 step D4: free stock providers (off), paid stock slots, the image-provider spike row.

ADR-0020 and ADR-0035, terms checked 2026-11-29 on the providers' own pages:
- ``pexels:stock`` and ``pixabay:stock`` (Tier F) ship **disabled**. They work only after the owner
  saves their own free key and switches them on. Published limits: Pexels 200 requests per hour and
  20,000 per month; Pixabay 100 requests per 60 s, with answers cached for 24 h.
- Paid stock slots (Tier P) have no adapter: they stay "not configured" and cannot be activated.
- ``cloudflare:flux-1-schnell`` (IMAGE, Tier F) records the image spike. No adapter, disabled:
  it cannot be switched on (ADR-0035).

Revision ID: 0021
Revises: 0020
Create Date: 2026-11-29
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NS = uuid.UUID("5d1e1c3a-6a0e-4a4b-9f3e-6c1b2e7d9a10")
PAID_NOTE = (
    "Not configured: TubeForge has no connection to this provider, so it cannot be activated and "
    "nothing can be bought. Buy on the provider's own site and import the file with its licence proof."
)

# code, capability, tier, licence, licence_url, commercial, data_use_training, limits, verified_url, notes
ROWS: list[tuple[str, str, str, str, str, str, bool | None, str, str, str]] = [
    (
        "pexels:stock", "STOCK", "F", "Pexels License (free, commercial use; attribution appreciated)",
        "https://www.pexels.com/license/", "YES", False,
        '{"requests_per_hour": 200, "requests_per_month": 20000, "cache_hours": 24}',
        "https://www.pexels.com/api/documentation/",
        "Off until you add your free key (pexels.com/api) and switch it on. Searches are cached for 24 h; "
        "only the one photo or video you pick is downloaded. Credit: 'Photo by … on Pexels'.",
    ),
    (
        "pixabay:stock", "STOCK", "F", "Pixabay Content License (free, commercial use; no credit needed)",
        "https://pixabay.com/service/license-summary/", "YES", False,
        '{"requests_per_minute": 100, "cache_hours": 24}',
        "https://pixabay.com/api/docs/",
        "Off until you add your free key (pixabay.com/api/docs) and switch it on. Answers are cached for "
        "24 h as Pixabay requires; no mass downloads; files you pick are stored on your PC.",
    ),
    *[
        (code, "STOCK", "P", "Per licence bought (standard, enhanced or editorial)", url, "REVIEW", None,
         "{}", url, PAID_NOTE)
        for code, url in (
            ("shutterstock:stock", "https://www.shutterstock.com"),
            ("adobe:stock", "https://stock.adobe.com"),
            ("storyblocks:stock", "https://www.storyblocks.com"),
            ("pond5:stock", "https://www.pond5.com"),
            ("getty:stock", "https://www.gettyimages.com"),
        )
    ],
    (
        "cloudflare:flux-1-schnell", "IMAGE", "F",
        "FLUX.1 [schnell] weights Apache-2.0; Cloudflare Workers AI terms",
        "https://developers.cloudflare.com/workers-ai/platform/pricing/", "REVIEW", False,
        '{"neurons_per_day": 10000}',
        "https://developers.cloudflare.com/workers-ai/platform/pricing/",
        "Image spike (ADR-0035): free daily allowance, commercial-OK model, but no adapter yet. "
        "Kept off; AI pictures would also need the 'altered or synthetic' disclosure.",
    ),
]  # fmt: skip
LIMITS = [("pexels:stock", "MONTH", 20000), ("pixabay:stock", "MINUTE", 100)]


def upgrade() -> None:
    for code, capability, tier, lic, lic_url, commercial, data_use, limits, url, notes in ROWS:
        op.execute(
            sa.text(
                "INSERT INTO provider_registry (code, capability, tier, enabled, paid_activation_step,"
                " licence, licence_url, commercial_use, data_use_training, languages, limits,"
                " verified_at, verified_url, notes)"
                " VALUES (:code, :capability, :tier, false, 0, :lic, :lic_url, :commercial, :data_use,"
                " '{}', CAST(:limits AS jsonb), DATE '2026-11-29', :url, :notes)"
                " ON CONFLICT (code) DO NOTHING"
            ).bindparams(
                code=code,
                capability=capability,
                tier=tier,
                lic=lic,
                lic_url=lic_url,
                commercial=commercial,
                data_use=data_use,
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
