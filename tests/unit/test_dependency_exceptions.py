"""Audit exceptions stay safe only while their condition holds (CLAUDE.md, Security row).

Pillow CVE-2026-137940 / GHSA-rr9w-vmjp-9cg9 (ImageMath integer divide crash) is skipped in
pip-audit until Pillow ships a fix (owner decision 2026-12-23). The skip is safe because
TubeForge never uses ImageMath; this test fails if that ever changes.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE = ("apps/api/tubeforge", "workers", "tools")


def test_pillow_imagemath_is_never_used() -> None:
    hits = [
        str(path.relative_to(ROOT))
        for folder in CODE
        for path in (ROOT / folder).rglob("*.py")
        if "ImageMath" in path.read_text(encoding="utf-8")
    ]
    assert hits == [], f"ImageMath is used in {hits}: remove the pip-audit skip only after Pillow is fixed"
