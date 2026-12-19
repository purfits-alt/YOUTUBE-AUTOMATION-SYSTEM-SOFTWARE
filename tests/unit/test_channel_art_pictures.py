"""Channel art from the channel's topic and related photos (owner request 2026-12-19, ADR-0046)."""

from __future__ import annotations

import uuid

import pytest
from PIL import Image
from tubeforge_agents.brand_pictures import brand_terms
from tubeforge_media import channel_art as ca

from tubeforge.research.blueprint import contrast_ratio

AI = {"niche": {"name": "Local AI models"}, "positioning": "Run open AI on your own computer."}
MONEY = {"niche": {"name": "Student budgets"}, "pillars": [{"name": "Saving money"}]}


@pytest.mark.parametrize(
    ("blueprint", "name", "motif"),
    [
        (AI, "Open Node AI", "circuit"),
        (MONEY, "Pocket Plan", "bars"),
        ({"positioning": "Calm ocean sounds for sleep"}, "Drift", "waves"),
        ({"description": "Planets and the night sky"}, "Up There", "stars"),
        ({"niche": {"name": "Chemistry at home"}}, "Lab Kid", "hexagons"),
        ({}, "Zebra Quill", "dots"),
        ({}, "Daily Tech Bits", "circuit"),  # no blueprint: the name decides
    ],
)
def test_the_pattern_follows_the_channel_topic(blueprint: dict[str, object], name: str, motif: str) -> None:
    assert ca.motif_for(blueprint, name) == motif
    assert ca.brand_from(blueprint, name, None).motif == motif


def test_the_same_name_always_gives_the_same_art_and_the_text_area_stays_clear() -> None:
    brand = ca.brand_from(AI, "Open Node AI", "Open AI on your PC")
    assert brand.seed == ca.brand_from({}, " open node ai ", None).seed
    a, b = ca.banner(brand, 3), ca.banner(brand, 3)
    assert a.image.tobytes() == b.image.tobytes() and a.style == "Band · Circuit"
    other = ca.banner(ca.brand_from(AI, "Another Channel", "Open AI on your PC"), 3)
    assert other.image.tobytes() != a.image.tobytes()
    img = Image.new("RGB", (400, 200), "#FFFFFF")
    ca.draw_motif(img, brand, (100, 50, 300, 150), alpha=200)
    assert img.crop((100, 50, 300, 150)).getcolors() == [(200 * 100, (255, 255, 255))]
    assert len(img.getcolors(100_000) or []) > 1  # the pattern is drawn around it


def _pic(colour: str) -> ca.Picture:
    return ca.Picture(Image.new("RGB", (1600, 900), colour), uuid.uuid4(), "Photo by A on Pexels",
                      "Pexels License", "Pexels", "local ai models")  # fmt: skip


@pytest.mark.parametrize("colour", ["#FFFFFF", "#000000", "#FFEE00"])
def test_photo_designs_keep_the_text_readable_whatever_the_photo(colour: str) -> None:
    brand = ca.brand_from(AI, "Open Node AI", "Open AI on your PC")
    for drawn in (
        ca.photo_banner(brand, _pic(colour), "centre"),
        ca.photo_banner(brand, _pic(colour), "band"),
        ca.photo_logo(brand, _pic(colour)),
    ):
        assert drawn.text_contrast >= ca.MIN_CONTRAST
        if drawn.image.size == ca.BANNER_SIZE:
            x0, y0, x1, y1 = ca.BANNER_SAFE
            assert all(x0 <= b[0] and b[2] <= x1 and y0 <= b[1] and b[3] <= y1 for b in drawn.text_boxes)
        else:
            assert drawn.image.size == (ca.LOGO_SIZE, ca.LOGO_SIZE)


def test_shading_is_checked_against_the_darkest_and_lightest_photo() -> None:
    opacity, ink, ratio = ca._shade_for_text("#0F172A", "#F8FAFC")
    lo, hi = ca._mix("#000000", "#0F172A", opacity), ca._mix("#FFFFFF", "#0F172A", opacity)
    assert ratio >= 4.5 and min(contrast_ratio(ink, lo), contrast_ratio(ink, hi)) == pytest.approx(ratio)
    assert opacity < 1.0  # the photo still shows through


def test_search_words_come_from_the_blueprint_then_the_name() -> None:
    bp = {**AI, "pillars": [{"name": "Hardware guides"}, {"name": "Local AI models"}]}
    assert brand_terms(bp, "OpenNodeAI Channel") == [
        "Local AI models",
        "Hardware guides",
        "Run open AI computer",
        "Open Node AI",
    ]
    assert brand_terms({}, "The Official Channel") == []


@pytest.mark.parametrize(("layout", "align"), [("centre", "centre"), ("band", "right"), ("left", "centre")])
def test_owner_banner_text_boxes_stay_in_the_area_every_device_shows(layout: str, align: str) -> None:
    """Owner request 2026-12-19: their photo, 1–3 text boxes, readable on phone, tablet, PC and TV."""
    brand = ca.brand_from(AI, "Open Node AI", None)
    boxes = [ca.TextBox("Open Node AI"), ca.TextBox("Run AI on your own PC", "subtitle"),
             ca.TextBox("New video every Friday", "small")]  # fmt: skip
    drawn = ca.designed_banner(brand, _pic("#FFFFFF"), layout, boxes, align)
    x0, y0, x1, y1 = ca.BANNER_SAFE
    assert drawn.image.size == ca.BANNER_SIZE and drawn.style == f"Your design · {layout}"
    assert len(drawn.text_boxes) == 3 and drawn.text_contrast >= ca.MIN_CONTRAST
    assert all(x0 <= b[0] and b[2] <= x1 and y0 <= b[1] and b[3] <= y1 for b in drawn.text_boxes)
    tops = [b[1] for b in drawn.text_boxes]
    assert tops == sorted(tops)  # stacked in the order written
    heights = [b[3] - b[1] for b in drawn.text_boxes]
    assert heights[0] > heights[1] > heights[2]  # title > subtitle > small
    lefts = [b[0] for b in drawn.text_boxes]
    if layout == "left":
        assert max(lefts) - min(lefts) <= 12  # all start at the left edge of the safe area
    if align == "right":
        rights = [b[2] for b in drawn.text_boxes]
        assert max(rights) - min(rights) <= 12


def test_owner_banner_needs_one_to_three_boxes_and_a_known_layout() -> None:
    brand = ca.brand_from(AI, "Open Node AI", None)
    with pytest.raises(ca.ArtError, match="1 to 3"):
        ca.designed_banner(brand, _pic("#000000"), "centre", [ca.TextBox("  ")])
    with pytest.raises(ca.ArtError, match="1 to 3"):
        ca.designed_banner(brand, _pic("#000000"), "centre", [ca.TextBox("a")] * 4)
    with pytest.raises(ca.ArtError, match="layouts"):
        ca.designed_banner(brand, _pic("#000000"), "diagonal", [ca.TextBox("a")])


def _png(w: int, h: int) -> bytes:
    import io

    buf = io.BytesIO()
    Image.new("RGB", (w, h), "#336699").save(buf, "PNG")
    return buf.getvalue()


def test_an_uploaded_design_is_fitted_to_youtubes_size() -> None:
    assert ca.fit_upload(_png(2560, 1440), "BANNER").size == (2560, 1440)
    assert ca.fit_upload(_png(3000, 2000), "BANNER").size == (2560, 1440)  # centre-cropped
    assert ca.fit_upload(_png(500, 300), "LOGO").size == (800, 800)
    with pytest.raises(ca.ArtError, match="at least 2048 × 1152"):
        ca.fit_upload(_png(1546, 423), "BANNER")
    with pytest.raises(ca.ArtError, match="could not be read"):
        ca.fit_upload(b"\x89PNG\r\n\x1a\nnot really", "LOGO")
