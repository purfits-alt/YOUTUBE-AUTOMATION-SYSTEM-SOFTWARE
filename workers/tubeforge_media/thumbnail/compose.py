"""The thumbnail composer (THUMBNAIL_SEO_SPEC §1.1–1.2).

- **Size:** 3840 × 2160 (Shorts 2160 × 3840), JPEG quality 90, sRGB. A frame smaller than half of that
  gives 1920 × 1080 instead, so nothing is enlarged more than 2×.
- **Base:** a frame of the owner's own final video, or a procedural background in the brand colours.
- **Overlay text:** at most 5 words on up to 3 lines, Source Sans Pro Black (SIL OFL 1.1) with a
  dark outline, in a layout (LEFT_TEXT, RIGHT_TEXT, CENTER, SPLIT) inside 5 % safe margins. A darker
  band ("scrim") is laid behind the text until the text reaches 4.5:1 contrast with what is behind it.

The composer measures what the checks need: where the text is, its cap height and its contrast.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Literal

from PIL import Image, ImageDraw, ImageFont, ImageOps

from tubeforge_media.channel_art import Brand, _diagonal, _rgb, check_drawable, font

Aspect = Literal["16:9", "9:16"]
Layout = Literal["LEFT_TEXT", "RIGHT_TEXT", "CENTER", "SPLIT"]
LAYOUTS: tuple[Layout, ...] = ("LEFT_TEXT", "RIGHT_TEXT", "CENTER", "SPLIT")
FULL = {"16:9": (3840, 2160), "9:16": (2160, 3840)}
SMALL = {"16:9": (1920, 1080), "9:16": (1080, 1920)}
JPEG_QUALITY = 90
MIN_CONTRAST = 4.5
MAX_LINES = 3
TEXT = "#FFFFFF"
OUTLINE = "#0B0B0F"
RENDERER = "tubeforge_media.thumbnail v1"


@dataclass(frozen=True)
class TextMeta:
    """What the checks need to know about the overlay text (in pixels of the full image)."""

    box: tuple[int, int, int, int]
    cap_px: float
    contrast: float
    drawn: bool  # False: the font cannot draw these letters (e.g. Urdu), so no text was put on


@dataclass(frozen=True)
class Composed:
    image: Image.Image
    jpeg: bytes
    text: TextMeta | None


def size_for(aspect: Aspect, base: Image.Image | None) -> tuple[int, int]:
    """3840 × 2160 unless the frame is smaller than half of that (never enlarge more than 2×)."""
    if base is None:
        return FULL[aspect]
    w, h = FULL[aspect]
    return FULL[aspect] if base.width * 2 >= w and base.height * 2 >= h else SMALL[aspect]


# ------------------------------------------------------------------------------------- luminance
_LINEAR = [
    ((c / 255) / 12.92 if c / 255 <= 0.04045 else ((c / 255 + 0.055) / 1.055) ** 2.4) for c in range(256)
]


def _luminances(img: Image.Image) -> list[float]:
    small = img.convert("RGB")
    if small.width > 240:
        small = small.resize((240, max(1, round(small.height * 240 / small.width))), Image.Resampling.BOX)
    raw = small.tobytes()
    return [
        0.2126 * _LINEAR[raw[i]] + 0.7152 * _LINEAR[raw[i + 1]] + 0.0722 * _LINEAR[raw[i + 2]]
        for i in range(0, len(raw), 3)
    ]


def background_contrast(img: Image.Image, box: tuple[int, int, int, int], text: str = TEXT) -> float:
    """Contrast of the text colour with what is behind it: 90 % of the pixels in the box reach it."""
    lums = sorted(_luminances(img.crop(box)))
    r, g, b = _rgb(text)
    lt = 0.2126 * _LINEAR[r] + 0.7152 * _LINEAR[g] + 0.0722 * _LINEAR[b]
    # The 10 % of pixels nearest to the text colour in brightness are the worst case.
    worst = lums[int(len(lums) * 0.9)] if lt > 0.5 else lums[int(len(lums) * 0.1)]
    hi, lo = max(lt, worst), min(lt, worst)
    return round((hi + 0.05) / (lo + 0.05), 2)


# ---------------------------------------------------------------------------------------- layout
def text_area(aspect: Aspect, layout: Layout, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """The box the text block must fit in (5 % safe margins; Shorts: inside the middle 70 %)."""
    w, h = size
    if aspect == "9:16":
        return round(w * 0.06), round(h * 0.18), round(w * 0.94), round(h * 0.50)
    box = {
        "LEFT_TEXT": (0.05, 0.08, 0.63, 0.92),
        "RIGHT_TEXT": (0.37, 0.08, 0.95, 0.92),
        "CENTER": (0.07, 0.18, 0.93, 0.82),
        "SPLIT": (0.45, 0.08, 0.96, 0.92),
    }[layout]
    return round(w * box[0]), round(h * box[1]), round(w * box[2]), round(h * box[3])


def _cover(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    return ImageOps.fit(img.convert("RGB"), size, Image.Resampling.LANCZOS)


def _procedural(brand: Brand, size: tuple[int, int]) -> Image.Image:
    """The brand's dark colour to its accent, diagonally, with a soft accent band (no text)."""
    small = (max(1, size[0] // 8), max(1, size[1] // 8))
    img = _diagonal(small, brand.dark, brand.accent).resize(size, Image.Resampling.BICUBIC)
    band = Image.new("L", size, 0)
    ImageDraw.Draw(band).ellipse((size[0] * 0.55, -size[1] * 0.3, size[0] * 1.4, size[1] * 0.9), fill=70)
    return Image.composite(Image.new("RGB", size, _rgb(brand.light)), img, band)


def _scrim(aspect: Aspect, layout: Layout, size: tuple[int, int], strength: float) -> Image.Image:
    """A mask (0–255) that darkens the side where the text goes."""
    w, h = size
    peak = round(255 * strength)
    if layout == "CENTER" and aspect == "16:9":
        return Image.new("L", size, round(peak * 0.8))

    def ramp(n: int, full_until: float, zero_at: float) -> list[int]:
        """``peak`` up to ``full_until`` of the length, then fading to 0 at ``zero_at``."""
        out = []
        for i in range(n):
            x = i / max(1, n - 1)
            t = 1.0 if x <= full_until else max(0.0, 1 - (x - full_until) / (zero_at - full_until))
            out.append(round(peak * t))
        return out

    if aspect == "9:16":  # the text sits in the upper middle: dark from the top, fading by 65 %
        strip = Image.new("L", (1, h))
        strip.putdata(ramp(h, 0.45, 0.68))
        return strip.resize(size)
    strip = Image.new("L", (w, 1))
    strip.putdata(ramp(w, 0.55, 0.85))  # dark on the left, where the text is
    if layout in ("RIGHT_TEXT", "SPLIT"):
        strip = ImageOps.mirror(strip)
    return strip.resize(size)


def _splits(text: str) -> list[list[str]]:
    """Ways to put the words on 1–3 lines, each balanced by length."""
    words = text.split()
    out: list[list[str]] = [[" ".join(words)]]
    for lines in range(2, min(MAX_LINES, len(words)) + 1):
        target = sum(len(x) for x in words) / lines
        split: list[str] = []
        cur: list[str] = []
        for i, word in enumerate(words):
            left = len(words) - i  # words still to place, including this one
            must_break = len(split) < lines - 1 and left == lines - 1 - len(split)
            if cur and (
                must_break or (len(" ".join([*cur, word])) > target * 1.2 and len(split) < lines - 1)
            ):
                split.append(" ".join(cur))
                cur = []
            cur.append(word)
        split.append(" ".join(cur))
        if len(split) == lines and split not in out:
            out.append(split)
    return out


def _fit(lines: list[str], max_w: int, max_h: int) -> tuple[ImageFont.FreeTypeFont, int]:
    """The largest Black weight at which every line fits the box; returns the font and line height."""
    size = max(24, int(max_h / max(1, len(lines)) / 1.05))
    while size > 24:
        f = font("black", size)
        widths = [f.getbbox(line)[2] - f.getbbox(line)[0] for line in lines]
        line_h = round(size * 1.02)
        if max(widths) <= max_w and line_h * len(lines) <= max_h:
            return f, line_h
        size = int(size * 0.94)
    return font("black", 24), 25


def compose(
    *,
    aspect: Aspect,
    layout: Layout,
    overlay_text: str,
    brand: Brand,
    base: Image.Image | None,
) -> Composed:
    """Draw one thumbnail. ``base`` is a frame of the owner's video (None: procedural background)."""
    size = size_for(aspect, base)
    if layout == "SPLIT" and base is not None and aspect == "16:9":
        img = _procedural(brand, size)
        left = round(size[0] * 0.42)
        img.paste(_cover(base, (left, size[1])), (0, 0))
    else:
        img = _cover(base, size) if base is not None else _procedural(brand, size)
    text = " ".join(overlay_text.split())
    if not text:
        return Composed(img, _jpeg(img), None)
    try:
        check_drawable(text)
    except Exception:
        return Composed(img, _jpeg(img), TextMeta((0, 0, 0, 0), 0.0, 0.0, drawn=False))
    area = text_area(aspect, layout, size)
    # The split with the biggest letters wins (fewer lines when equal).
    lines, (f, line_h) = max(
        ((lines, _fit(lines, area[2] - area[0], area[3] - area[1])) for lines in _splits(text)),
        key=lambda x: (x[1][0].size, -len(x[0])),
    )
    block_h = line_h * len(lines)
    top = area[1] + (area[3] - area[1] - block_h) // 2
    anchor_x = {"LEFT_TEXT": area[0], "RIGHT_TEXT": area[2], "SPLIT": area[0]}.get(
        layout if aspect == "16:9" else "CENTER", (area[0] + area[2]) // 2
    )
    anchor = {"LEFT_TEXT": "la", "RIGHT_TEXT": "ra", "SPLIT": "la"}.get(
        layout if aspect == "16:9" else "CENTER", "ma"
    )
    # Measure the box the text will cover, then darken behind it until the text reaches 4.5:1.
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    boxes = [
        probe.textbbox((anchor_x, top + i * line_h), line, font=f, anchor=anchor)
        for i, line in enumerate(lines)
    ]
    box = (
        int(min(b[0] for b in boxes)),
        int(min(b[1] for b in boxes)),
        int(max(b[2] for b in boxes)),
        int(max(b[3] for b in boxes)),
    )
    shaded = img
    contrast = background_contrast(img, box)
    for strength in (0.55, 0.7, 0.82, 0.92):
        if contrast >= MIN_CONTRAST:
            break
        mask = _scrim(aspect, layout, size, strength)
        shaded = Image.composite(Image.new("RGB", size, _rgb(OUTLINE)), img, mask)
        contrast = background_contrast(shaded, box)
    draw = ImageDraw.Draw(shaded)
    stroke = max(4, f.size // 14)
    for i, line in enumerate(lines):
        draw.text(
            (anchor_x, top + i * line_h), line, font=f, fill=TEXT, anchor=anchor,
            stroke_width=stroke, stroke_fill=OUTLINE,
        )  # fmt: skip
    cap = f.getbbox("H")
    meta = TextMeta(box, float(cap[3] - cap[1]), contrast, drawn=True)
    return Composed(shaded, _jpeg(shaded), meta)


def _jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    return buf.getvalue()
