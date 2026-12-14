"""The SEMRS brand kit (ADR-0044) is generated, complete, and only static files."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "brand-kits" / "semrs"
TEXT = {".svg", ".json", ".css", ".md"}


def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gen_brand_kit", ROOT / "tools" / "gen_brand_kit.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look themselves up here
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def fresh(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _generator().main(tmp_path_factory.mktemp("kit") / "semrs")  # type: ignore[no-any-return]


def test_the_committed_kit_is_current(fresh: Path) -> None:
    made = {p.relative_to(fresh) for p in fresh.rglob("*") if p.is_file()}
    committed = {p.relative_to(KIT) for p in KIT.rglob("*") if p.is_file()}
    assert made == committed, "run: uv run python tools/gen_brand_kit.py"
    for rel in sorted(made):
        if rel.suffix in TEXT:
            assert (KIT / rel).read_text(encoding="utf-8") == (fresh / rel).read_text(encoding="utf-8"), (
                f"{rel} is stale: run tools/gen_brand_kit.py"
            )


def test_every_product_has_an_app_icon_and_the_kit_has_its_parts() -> None:
    for product in ("semrs-com", "semrs-theme", "semrs-plugins", "semrs-connect", "semrs-authenticator"):
        for ext in ("svg", "png"):
            assert (KIT / "products" / f"{product}.{ext}").is_file()
        with Image.open(KIT / "products" / f"{product}.png") as img:
            assert img.size == (512, 512)
    assert len(list((KIT / "icons").glob("*.svg"))) >= 24
    assert len(list((KIT / "icons" / "png").glob("*.png"))) == len(list((KIT / "icons").glob("*.svg")))
    assert len(list((KIT / "motion").glob("*.json"))) == 4
    assert (KIT / "emoji" / "LICENSE").read_text(encoding="utf-8").startswith("Copyright")
    assert (KIT / "captions" / "caption-sample.png").is_file()
    colours = json.loads((KIT / "tokens" / "colors.json").read_text(encoding="utf-8"))
    assert {"navy", "gold", "ivory"} <= colours.keys()
    css = (KIT / "tokens" / "tokens.css").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in css and "prefers-color-scheme: dark" in css


def test_the_kit_is_static_files_with_no_code_or_outside_links() -> None:
    """No scripts or event handlers in the SVGs, and no web addresses except licences and the font."""
    allowed = ("http://www.w3.org/2000/svg", "https://github.com/adobe-fonts/source-sans")
    for path in KIT.rglob("*"):
        assert path.suffix not in {".js", ".mjs", ".html", ".php", ".exe", ".ps1", ".py"}, path
        if path.suffix == ".svg":
            text = path.read_text(encoding="utf-8")
            assert "<script" not in text and not re.search(r"\son\w+=", text), path
            assert set(re.findall(r"https?://[^\s\"')]+", text)) <= set(allowed), path


def test_lottie_files_are_valid_documents() -> None:
    for path in (KIT / "motion").glob("*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        assert doc["v"] and doc["fr"] > 0 and doc["op"] > doc["ip"] and doc["layers"], path
