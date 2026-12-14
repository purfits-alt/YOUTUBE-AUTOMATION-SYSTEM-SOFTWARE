"""Put a brand kit's pictures into the asset library (ADR-0044).

A brand kit is a folder of static files made by ``tools/gen_brand_kit.py`` (``brand-kits/<name>/``).
Its PNG pictures (logo, app icons, UI icons, caption sample, emoji) become library assets with a
rights record, so SEMRS videos can use them. Safe to re-run: a picture already in the library (same
SHA-256) is skipped. Nothing here talks to the products the kit is for.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.assets import Rights, add_asset
from tubeforge.config import REPO_ROOT
from tubeforge.db.models import MediaAsset

KITS = REPO_ROOT / "brand-kits"
NOTO = "https://github.com/googlefonts/noto-emoji"
OFL = "https://openfontlicense.org/open-font-license-official-text/"


@dataclass(frozen=True)
class Imported:
    added: int
    skipped: int


def _rights(kit: str, rel: str) -> Rights:
    lineage = {"brand_kit": kit, "file": rel}
    if rel.startswith("emoji/"):
        return Rights(
            basis="STOCK_FREE_LICENCE", licence_name="SIL Open Font License 1.1", commercial_use_allowed=True,
            licence_url=OFL, attribution_text="Noto Emoji by Google", source_provider="Noto Emoji",
            source_url=NOTO, lineage=lineage,
        )  # fmt: skip
    return Rights(
        basis="OWNER_CREATED", licence_name="Owner's own artwork", commercial_use_allowed=True,
        attribution_text=f"{kit.upper()} brand kit · {rel}", source_provider="tools/gen_brand_kit.py",
        lineage=lineage,
    )  # fmt: skip


def pictures(folder: Path) -> list[Path]:
    """The kit's PNG files in a fixed order (hidden scratch files excluded)."""
    return sorted(p for p in folder.rglob("*.png") if not p.name.startswith("."))


def import_kit(db: Session, data_dir: Path, name: str = "semrs", *, folder: Path | None = None) -> Imported:
    """Add the kit's pictures to the library (flushed, not committed)."""
    root = folder or KITS / name
    if not root.is_dir():
        raise FileNotFoundError(f"no brand kit at {root}")
    added = skipped = 0
    for path in pictures(root):
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if db.scalar(select(MediaAsset.id).where(MediaAsset.sha256 == sha, MediaAsset.deleted_at.is_(None))):
            skipped += 1
            continue
        with Image.open(path) as img:
            width, height = img.size
        add_asset(
            db, data_dir, data, mime_type="image/png", kind="IMAGE", origin="PROCEDURAL",
            rights=_rights(name, path.relative_to(root).as_posix()), created_by=("SYSTEM", "brand-kit"),
            width=width, height=height,
        )  # fmt: skip
        added += 1
    return Imported(added, skipped)
