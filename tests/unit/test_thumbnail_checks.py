"""Thumbnail checks and composer (THUMBNAIL_SEO_SPEC §1.3, §4 "Thumbnail fixtures")."""

from __future__ import annotations

import io

import pytest
from PIL import Image
from tubeforge_agents import thumbnails as th
from tubeforge_media.channel_art import Brand
from tubeforge_media.thumbnail import checks as chk
from tubeforge_media.thumbnail.compose import TextMeta, compose, size_for

BRAND = Brand("Open Node AI", "", "#101826", "#E8F0FF", "#2F80ED", ["#101826", "#2F80ED", "#E8F0FF"])


def _jpeg(size: tuple[int, int], colour: str = "#336699") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _status(found: list[chk.Check]) -> dict[str, str]:
    return {c.code: c.status for c in found}


def test_a_drawn_thumbnail_passes_every_check() -> None:
    frame = Image.effect_mandelbrot((1920, 1080), (-2, -1.2, 1, 1.2), 100).convert("RGB")
    for layout in ("LEFT_TEXT", "RIGHT_TEXT", "CENTER", "SPLIT"):
        drawn = compose(
            aspect="16:9", layout=layout, overlay_text="Where 9,000 rupees went", brand=BRAND, base=frame
        )
        assert drawn.image.size == (3840, 2160)
        found = chk.run_checks(
            drawn.jpeg, aspect="16:9", overlay_text="Where 9,000 rupees went", text=drawn.text,
            allowed_numbers={"9000"},
        )  # fmt: skip
        assert chk.passed(found), found
        assert all(c.status == "PASS" for c in found), found


def test_a_bright_frame_gets_a_darker_band_until_the_text_reads() -> None:
    white = Image.new("RGB", (1920, 1080), "#FAFAFA")
    drawn = compose(aspect="16:9", layout="LEFT_TEXT", overlay_text="Sleep better", brand=BRAND, base=white)
    assert drawn.text is not None and drawn.text.contrast >= 4.5


def test_size_never_enlarges_more_than_twice_and_shorts_are_tall() -> None:
    assert size_for("16:9", Image.new("RGB", (1920, 1080))) == (3840, 2160)
    assert size_for("16:9", Image.new("RGB", (1280, 720))) == (1920, 1080)
    assert size_for("9:16", None) == (2160, 3840)
    short = compose(aspect="9:16", layout="CENTER", overlay_text="One habit", brand=BRAND, base=None)
    found = chk.run_checks(
        short.jpeg, aspect="9:16", overlay_text="One habit", text=short.text, allowed_numbers=set()
    )
    assert _status(found)["SAFE_AREA"] == "PASS" and short.image.size == (2160, 3840)


def test_fixtures_low_contrast_tiny_text_wrong_aspect_and_too_large() -> None:
    data = _jpeg((1920, 1080))
    low = chk.run_checks(
        data,
        aspect="16:9",
        overlay_text="Hi",
        text=TextMeta((0, 0, 10, 10), 200, 2.1, True),
        allowed_numbers=None,
    )
    assert _status(low)["CONTRAST"] == "FAIL" and not chk.passed(low)
    tiny = chk.run_checks(
        data,
        aspect="16:9",
        overlay_text="Hi",
        text=TextMeta((0, 0, 10, 10), 60, 9.0, True),
        allowed_numbers=None,
    )
    assert _status(tiny)["SMALL_SIZE"] == "WARN" and chk.passed(tiny)  # a warning can still be chosen
    square = chk.run_checks(
        _jpeg((1000, 1000)), aspect="16:9", overlay_text="", text=None, allowed_numbers=None
    )
    assert _status(square)["DIMENSIONS"] == "FAIL"
    small = chk.run_checks(_jpeg((560, 315)), aspect="16:9", overlay_text="", text=None, allowed_numbers=None)
    assert _status(small)["DIMENSIONS"] == "FAIL"  # under 640 px
    huge = data + b"\0" * (chk.MAX_BYTES + 1)  # a JPEG with 50 MB of padding after it
    assert (
        _status(chk.run_checks(huge, aspect="16:9", overlay_text="", text=None, allowed_numbers=None))["FILE"]
        == "FAIL"
    )
    buf = io.BytesIO()
    Image.new("RGB", (1920, 1080)).save(buf, format="WEBP")
    assert (
        _status(
            chk.run_checks(buf.getvalue(), aspect="16:9", overlay_text="", text=None, allowed_numbers=None)
        )["FILE"]
        == "FAIL"
    )


@pytest.mark.parametrize(
    ("text", "fake"),
    [
        ("LIVE: rent prices", True),
        ("Not clickbait!", True),
        ("You won't believe this", True),
        ("Free iPhone giveaway", True),
        ("▶ Watch now", True),
        ("Live longer, sleep better", False),
        ("Where 9,000 rupees went", False),
    ],
)
def test_fake_interface_and_bait_phrases(text: str, fake: bool) -> None:
    assert bool(chk.fake_ui(text)) is fake


def test_numbers_must_come_from_the_video_and_words_are_counted() -> None:
    assert chk.numbers("Save 9,000 or 12.5% in 3 weeks.") == {"9000", "12.5%", "3"}
    found = chk.run_checks(_jpeg((1920, 1080)), aspect="16:9", overlay_text="50,000 saved", text=None,
                           allowed_numbers={"9000"})  # fmt: skip
    assert _status(found)["NUMBERS"] == "FAIL"
    seven = "one two three four five six seven"
    many = chk.run_checks(_jpeg((1920, 1080)), aspect="16:9", overlay_text=seven, text=None,
                          allowed_numbers=None)  # fmt: skip
    assert _status(many)["WORDS"] == "WARN"


def test_urdu_text_is_not_drawn_with_a_latin_font_and_says_so() -> None:
    drawn = compose(aspect="16:9", layout="CENTER", overlay_text="نیند بہتر", brand=BRAND, base=None)
    assert drawn.text is not None and not drawn.text.drawn
    found = chk.run_checks(
        drawn.jpeg, aspect="16:9", overlay_text="نیند بہتر", text=drawn.text, allowed_numbers=set()
    )
    assert _status(found)["TEXT_DRAWN"] == "WARN"


def test_a18_concepts_are_cleaned_in_code() -> None:
    base = {
        "concept": "c",
        "base": "FRAME",
        "frame_time_s": 99.0,
        "layout": "LEFT_TEXT",
        "honesty_check": "ok",
    }
    kept, dropped = th.clean_concepts(
        [
            {**base, "overlay_text": "Where 9,000 rupees went"},
            {**base, "overlay_text": "Where 9,000 rupees went"},  # duplicate
            {**base, "overlay_text": "one two three four five six seven"},
            {**base, "overlay_text": "Save 50%"},
            {**base, "overlay_text": "Own photo", "base": "OWNER_PHOTO", "layout": "ODD"},
        ],
        allowed={"9000"},
        duration_s=30.0,
        hook_s=4.0,
    )
    assert [k.overlay_text for k in kept] == ["Where 9,000 rupees went", "Own photo"]
    assert kept[0].frame_time_s == 4.0  # outside the video → the hook scene
    assert kept[1].base == "PROCEDURAL" and kept[1].layout == "LEFT_TEXT"
    assert len(dropped) == 3 and any("number" in d for d in dropped)
