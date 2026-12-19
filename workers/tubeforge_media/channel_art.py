"""Channel art drawn from the approved blueprint (owner request 2026-11-15, roadmap Phase 8 task 7).

- **Logo** 800 × 800 PNG, readable when YouTube crops it to a circle: everything stays inside the
  central circle. 3 variants.
- **Banner** 2560 × 1440 PNG: the name and tagline stay inside the area every device shows (the
  centre 1546 × 423), so TV, desktop and phone all show them. 3 variants.
- **Video watermark** 150 × 150 PNG made from the owner's own brand logo (transparent background).

Drawn with Pillow from the blueprint's palette, the installed Source Sans Pro font (SIL OFL 1.1)
and the channel's name; no AI image model. Since 2026-12-19 (owner request, ADR-0046):

- every drawing carries a **topic pattern** chosen from the blueprint's content (circuit lines for
  tech, waves for nature and calm, rising bars for money, hexagons for science, stars for space,
  dots otherwise) and laid out from the channel's name, so each channel gets its own art;
- when a free stock site is connected, a **related photo** (found by the niche, pillars and name,
  most related first, only licences that need no credit) becomes the background of two banners and
  one logo. The photo is stored with its own rights record and named in the art's rights record.

Text colour is chosen so it reaches at least 4.5:1 contrast with what is behind it (over a photo:
against the darkest and the lightest pixel the photo could have). TubeForge never uploads art to
YouTube: the owner downloads the chosen files and sets them in YouTube Studio.
"""

from __future__ import annotations

import hashlib
import io
import math
import random
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import font_source_sans_pro
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from tubeforge import progress
from tubeforge.assets import Rights, add_asset, read_blob, usable
from tubeforge.db.ids import uuid7
from tubeforge.db.models import Channel, ChannelArt, MediaAsset
from tubeforge.research.blueprint import contrast_ratio

LOGO_SIZE = 800
LOGO_SAFE_RADIUS = 340  # YouTube shows the logo as a circle; keep marks inside this radius
BANNER_SIZE = (2560, 1440)
#: Visible on every device: the centre 1546 × 423 (YouTube's banner guidance).
BANNER_SAFE = (507, 508, 2053, 931)
BANNER_PAD = 36
WATERMARK_SIZE = 150
MIN_CONTRAST = 4.5
VARIANTS = 3
MAX_UPLOAD_PIXELS = 40_000_000
RENDERER = "tubeforge_media.channel_art v1"
FONT = {
    "name": "Source Sans Pro",
    "licence": "OFL-1.1",
    "licence_url": "https://openfontlicense.org/open-font-license-official-text/",
    "package": "font-source-sans-pro 0.0.1",
}
#: Scripts Source Sans Pro can draw: Latin (incl. extended), Greek, Cyrillic, punctuation.
_DRAWABLE = re.compile(r"^[ -ɏͰ-ϿЀ-ӿ‐-›€]*$")


class ArtError(Exception):
    """Channel art could not be made; the message is for the owner."""


@dataclass(frozen=True)
class Brand:
    name: str
    tagline: str
    dark: str
    light: str
    accent: str
    palette: list[str]
    motif: str = "dots"  # topic pattern from the blueprint's content (owner request 2026-12-19)
    seed: int = 0  # from the channel's name: the same channel always gets the same layout


@dataclass(frozen=True)
class Picture:
    """A related free stock photo for the channel art, already stored with its rights record."""

    image: Image.Image
    asset_id: uuid.UUID
    credit: str
    licence: str
    provider: str
    term: str


@dataclass(frozen=True)
class Drawn:
    image: Image.Image
    text_boxes: list[tuple[int, int, int, int]]
    text_contrast: float
    style: str


# --------------------------------------------------------------------------------------- colours
def _rgb(hex_colour: str) -> tuple[int, int, int]:
    return int(hex_colour[1:3], 16), int(hex_colour[3:5], 16), int(hex_colour[5:7], 16)


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def _mix(a: str, b: str, t: float) -> str:
    ra, rb = _rgb(a), _rgb(b)
    return _hex(
        (
            round(ra[0] + (rb[0] - ra[0]) * t),
            round(ra[1] + (rb[1] - ra[1]) * t),
            round(ra[2] + (rb[2] - ra[2]) * t),
        )
    )


def readable_mix(dark: str, accent: str, t: float, prefer: str | None = None) -> str:
    """The furthest blend from dark towards accent (≤ t) behind which text still reaches 4.5:1."""
    while t > 0.05:
        mixed = _mix(dark, accent, t)
        if text_colour(dark, mixed, prefer=prefer)[1] >= MIN_CONTRAST:
            return mixed
        t -= 0.05
    return dark


def text_colour(*backgrounds: str, prefer: str | None = None) -> tuple[str, float]:
    """The colour with the best worst-case contrast against every background (≥ 4.5 where possible)."""
    options = [c for c in (prefer, "#FFFFFF", "#111111") if c]
    best = max(options, key=lambda c: min(contrast_ratio(c, bg) for bg in backgrounds))
    return best, min(contrast_ratio(best, bg) for bg in backgrounds)


def brand_from(blueprint: dict[str, Any], name: str, tagline: str | None) -> Brand:
    brand = blueprint.get("brand", {})
    palette = [
        str(p["hex"]).upper()
        for p in brand.get("palette", [])
        if re.match(r"^#[0-9A-Fa-f]{6}$", str(p.get("hex")))
    ]
    pair = brand.get("contrast_pair") or {}
    if len(palette) < 2:
        palette = ["#1B1F3B", "#F5F3EE", "#E4572E", "#17BEBB"]
    by_lum = sorted(palette, key=lambda h: contrast_ratio(h, "#000000"))
    dark = str(pair.get("background") or by_lum[0]).upper()
    light = str(pair.get("text") or by_lum[-1]).upper()
    if contrast_ratio(dark, light) < MIN_CONTRAST:
        dark, light = by_lum[0], by_lum[-1]
    # Keep the palette's hue but make sure text can be read: deepen the dark colour and lighten the
    # light one until they reach strong contrast (a palette of mid tones would otherwise fail 4.5:1).
    for _ in range(20):
        if contrast_ratio(dark, "#FFFFFF") >= 7.0:
            break
        dark = _mix(dark, "#000000", 0.15)
    for _ in range(20):
        if contrast_ratio(light, dark) >= 7.0:
            break
        light = _mix(light, "#FFFFFF", 0.2)
    accents = [h for h in palette if h not in (dark, light)] or [light]
    accent = max(accents, key=_saturation)
    return Brand(
        name=name.strip(),
        tagline=(tagline or default_tagline(blueprint)).strip(),
        dark=dark,
        light=light,
        accent=accent,
        palette=palette,
        motif=motif_for(blueprint, name),
        seed=name_seed(name),
    )


def _saturation(hex_colour: str) -> float:
    r, g, b = (c / 255 for c in _rgb(hex_colour))
    mx, mn = max(r, g, b), min(r, g, b)
    return 0.0 if mx == 0 else (mx - mn) / mx


#: Topic words → pattern. The first motif whose words appear in the blueprint (else the name) wins.
MOTIFS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("stars", ("space", "astronomy", "planet", "planets", "sky", "star", "stars", "cosmos", "nasa",
               "rocket", "galaxy")),
    ("circuit", ("ai", "tech", "technology", "code", "coding", "software", "computer", "computers",
                 "model", "models", "data", "programming", "developer", "node", "gadget", "gadgets",
                 "robot", "robots", "digital", "crypto", "cyber", "app", "apps")),
    ("bars", ("money", "finance", "financial", "budget", "budgets", "invest", "investing", "stock",
              "stocks", "business", "income", "saving", "savings", "market", "economy", "wealth")),
    ("hexagons", ("science", "chemistry", "physics", "biology", "lab", "research", "health",
                  "medicine", "brain", "molecule", "engineering")),
    ("waves", ("nature", "calm", "sleep", "ocean", "sea", "travel", "relax", "relaxing", "meditation",
               "music", "wellness", "yoga", "water", "garden", "outdoors", "food", "cooking")),
)  # fmt: skip
MOTIF_LABEL = {"stars": "Stars", "circuit": "Circuit", "bars": "Rising bars", "hexagons": "Hexagons",
               "waves": "Waves", "dots": "Dots"}  # fmt: skip


def name_seed(name: str) -> int:
    return int.from_bytes(hashlib.sha256(name.strip().lower().encode()).digest()[:4], "big")


def topic_text(blueprint: dict[str, Any], name: str = "") -> str:
    """The words that say what the channel is about: niche, pillars, positioning, description, name."""
    niche = blueprint.get("niche") or {}
    pillars = " ".join(str(p.get("name", "")) for p in blueprint.get("pillars", []) if isinstance(p, dict))
    return " ".join(
        [
            str(niche.get("name", "")) if isinstance(niche, dict) else "",
            pillars,
            str(blueprint.get("positioning") or ""),
            str(blueprint.get("description") or ""),
            name,
        ]
    )


def motif_for(blueprint: dict[str, Any], name: str) -> str:
    words = set(re.findall(r"[a-z]+", topic_text(blueprint, name).lower()))
    for motif, keys in MOTIFS:
        if words & set(keys):
            return motif
    return "dots"


def draw_motif(
    img: Image.Image,
    brand: Brand,
    keep_clear: tuple[int, int, int, int] | None,
    *,
    alpha: int = 80,
    colour: str | None = None,
) -> None:
    """Lay the brand's topic pattern over ``img``, never inside ``keep_clear`` (the text area, so
    the text contrast is unchanged). Same name → same layout."""
    w, h = img.size
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    r, g, b = _rgb(colour or brand.accent)
    ink = (r, g, b, alpha)
    rnd = random.Random(brand.seed)  # noqa: S311 - a layout, not a secret
    unit = max(w, h) // 24
    if brand.motif == "circuit":
        for _ in range(26):
            x, y = rnd.randrange(0, w), rnd.randrange(0, h)
            pts = [(x, y)]
            for _ in range(rnd.randint(2, 4)):
                if rnd.random() < 0.5:
                    x += rnd.choice((-1, 1)) * rnd.randint(2, 6) * unit // 2
                else:
                    y += rnd.choice((-1, 1)) * rnd.randint(2, 6) * unit // 2
                pts.append((x, y))
            d.line(pts, fill=ink, width=max(4, unit // 8))
            ex, ey = pts[-1]
            rr = max(6, unit // 4)
            d.ellipse((ex - rr, ey - rr, ex + rr, ey + rr), outline=ink, width=max(3, unit // 10))
    elif brand.motif == "waves":
        step = unit
        for row in range(-1, h // step + 2):
            phase, amp = rnd.random() * 6.28, unit * (0.3 + rnd.random() * 0.4)
            y0 = row * step * 1.6
            wave = [
                (float(px), y0 + amp * math.sin(px / (unit * 2.2) + phase))
                for px in range(0, w + unit, unit // 3)
            ]
            d.line(wave, fill=ink, width=max(3, unit // 10))
    elif brand.motif == "bars":
        n = 14
        bw = w / (n * 1.6)
        for i in range(n):
            bx = i * bw * 1.6 + bw * 0.3
            top = h - (0.15 + 0.7 * (i / n) * (0.7 + 0.3 * rnd.random())) * h
            d.rounded_rectangle((bx, top, bx + bw, h), radius=int(bw / 4), fill=ink)
    elif brand.motif == "hexagons":
        rad = unit * 0.9
        for row in range(int(h / (rad * 1.5)) + 2):
            for col in range(int(w / (rad * 1.73)) + 2):
                if rnd.random() < 0.55:
                    continue
                cx = col * rad * 1.73 + (rad * 0.87 if row % 2 else 0)
                cy = row * rad * 1.5
                hexagon = [
                    (cx + rad * math.cos(a), cy + rad * math.sin(a))
                    for a in (0.5236 + k * 1.0472 for k in range(6))
                ]
                d.polygon(hexagon, outline=ink, width=max(3, unit // 10))
    elif brand.motif == "stars":
        for _ in range(140):
            x, y = rnd.randrange(0, w), rnd.randrange(0, h)
            rr = rnd.choice((2, 3, 4, 6)) * max(1, unit // 24)
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=(r, g, b, min(255, alpha + 60)))
        for _ in range(3):
            x, y, rr = rnd.randrange(0, w), rnd.randrange(0, h), unit * rnd.randint(2, 4)
            d.ellipse((x - rr, y - rr, x + rr, y + rr), outline=ink, width=max(3, unit // 12))
    else:  # dots
        gap = unit
        for yy in range(gap // 2, h, gap):
            for xx in range(gap // 2, w, gap):
                rr = max(2, int(gap * (0.08 + 0.14 * rnd.random())))
                d.ellipse((xx - rr, yy - rr, xx + rr, yy + rr), fill=ink)
    if keep_clear is not None:
        d.rectangle(keep_clear, fill=(0, 0, 0, 0))
    base = img.convert("RGBA")
    base.alpha_composite(layer)
    img.paste(base.convert(img.mode))


def _cover(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Scale and centre-crop a photo to fill ``size``."""
    w, h = size
    scale = max(w / img.width, h / img.height)
    resized = img.convert("RGB").resize(
        (max(w, round(img.width * scale)), max(h, round(img.height * scale))), Image.Resampling.LANCZOS
    )
    left, top = (resized.width - w) // 2, (resized.height - h) // 2
    return resized.crop((left, top, left + w, top + h))


def _shade_for_text(dark: str, prefer: str) -> tuple[float, str, float]:
    """The least opacity of ``dark`` over a photo that keeps text readable (≥ 4.5:1) whatever the
    photo shows: checked against the photo's darkest (black) and lightest (white) possible pixel."""
    for a in (0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0):
        lo, hi = _mix("#000000", dark, a), _mix("#FFFFFF", dark, a)
        ink, ratio = text_colour(lo, hi, prefer=prefer)
        if ratio >= MIN_CONTRAST:
            return a, ink, ratio
    ink, ratio = text_colour(dark, prefer=prefer)
    return 1.0, ink, ratio


def _veil(img: Image.Image, box: tuple[int, int, int, int], colour: str, opacity: float) -> None:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    r, g, b = _rgb(colour)
    ImageDraw.Draw(layer).rectangle(box, fill=(r, g, b, round(255 * opacity)))
    base = img.convert("RGBA")
    base.alpha_composite(layer)
    img.paste(base.convert("RGB"))


def default_tagline(blueprint: dict[str, Any]) -> str:
    """A short line from the blueprint's positioning (else description), cut at a word."""
    text = str(blueprint.get("positioning") or blueprint.get("description") or "").strip()
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0].rstrip(".")
    if len(first) <= 70:
        return first
    return first[:70].rsplit(" ", 1)[0].rstrip(",;:—-") + "…"


def initials(name: str) -> str:
    words = re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])|\w+", name, flags=re.UNICODE)
    letters = [w[0].upper() for w in words if w and w[0].isalnum()]
    return "".join(letters[:2]) or name[:1].upper()


def check_drawable(*texts: str) -> None:
    for text in texts:
        if not _DRAWABLE.match(text):
            raise ArtError(
                f"“{text[:40]}” uses letters the installed font (Source Sans Pro) cannot draw. Urdu and "
                "other scripts arrive with the voice step of Phase 8; for now, change the tagline, or "
                "give the channel a Latin-letter name."
            )


# ------------------------------------------------------------------------------------------ fonts
def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    key = {
        "black": "SourceSansProBlack",
        "bold": "SourceSansProBold",
        "semibold": "SourceSansProSemibold",
        "regular": "SourceSansPro",
    }[weight]
    return ImageFont.truetype(str(font_source_sans_pro.font_files_ttf[key]), size)


def fit(text: str, weight: str, max_w: int, max_h: int, start: int) -> ImageFont.FreeTypeFont:
    """The largest size ≤ start at which the text fits the box."""
    size = start
    while size > 12:
        f = font(weight, size)
        left, top, right, bottom = f.getbbox(text)
        if right - left <= max_w and bottom - top <= max_h:
            return f
        size = int(size * 0.92)
    return font(weight, 12)


def _draw_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    f: ImageFont.FreeTypeFont,
    fill: str,
    anchor: str,
) -> tuple[int, int, int, int]:
    draw.text(xy, text, font=f, fill=fill, anchor=anchor)
    box = draw.textbbox(xy, text, font=f, anchor=anchor)
    return int(box[0]), int(box[1]), int(box[2]), int(box[3])


def _gradient(size: tuple[int, int], a: str, b: str) -> Image.Image:
    """Left-to-right gradient from colour a to colour b."""
    strip = Image.new("RGB", (256, 1))
    for i in range(256):
        strip.putpixel((i, 0), _rgb(_mix(a, b, i / 255)))
    return strip.resize(size, Image.Resampling.BILINEAR)


def _diagonal(size: tuple[int, int], a: str, b: str) -> Image.Image:
    w, h = size
    img = Image.new("RGB", size)
    px = img.load()
    assert px is not None
    ra, rb = _rgb(a), _rgb(b)
    span = w + h - 2
    for y in range(h):
        for x in range(0, w, 4):
            t = (x + y) / span
            c = (
                round(ra[0] + (rb[0] - ra[0]) * t),
                round(ra[1] + (rb[1] - ra[1]) * t),
                round(ra[2] + (rb[2] - ra[2]) * t),
            )
            for dx in range(4):
                if x + dx < w:
                    px[x + dx, y] = c
    return img


# ------------------------------------------------------------------------------------------- logo
def logo(brand: Brand, variant: int) -> Drawn:
    """800 × 800; every mark stays inside the central circle YouTube shows."""
    size, c = LOGO_SIZE, LOGO_SIZE / 2
    mono = initials(brand.name)
    if variant == 1:  # monogram on dark with an accent ring
        img = Image.new("RGB", (size, size), brand.dark)
        d = ImageDraw.Draw(img)
        r = LOGO_SAFE_RADIUS - 10
        d.ellipse((c - r, c - r, c + r, c + r), outline=brand.accent, width=18)
        ink, ratio = text_colour(brand.dark, prefer=brand.light)
        f = fit(mono, "black", int(r * 1.15), int(r * 0.9), 420)
        box = _draw_text(d, (c, c), mono, f, ink, "mm")
        style = "Monogram ring"
    elif variant == 2:  # diagonal gradient, monogram, accent bar
        end = readable_mix(brand.dark, brand.accent, 0.55, prefer=brand.light)
        img = _diagonal((size, size), brand.dark, end)
        d = ImageDraw.Draw(img)
        ink, ratio = text_colour(brand.dark, end, prefer=brand.light)
        f = fit(mono, "bold", int(LOGO_SAFE_RADIUS * 1.3), int(LOGO_SAFE_RADIUS * 0.85), 400)
        box = _draw_text(d, (c, c - 20), mono, f, ink, "mm")
        d.rounded_rectangle((c - 90, box[3] + 30, c + 90, box[3] + 54), radius=12, fill=ink)
        style = "Gradient"
    else:  # light badge: filled disc with the monogram
        img = Image.new("RGB", (size, size), brand.light)
        d = ImageDraw.Draw(img)
        r = LOGO_SAFE_RADIUS - 30
        disc = brand.dark
        d.ellipse((c - r, c - r, c + r, c + r), fill=disc)
        d.ellipse((c - r - 22, c - r - 22, c + r + 22, c + r + 22), outline=brand.accent, width=8)
        ink, ratio = text_colour(disc, prefer=brand.light)
        f = fit(mono, "black", int(r * 1.2), int(r * 0.9), 380)
        box = _draw_text(d, (c, c), mono, f, ink, "mm")
        style = "Badge"
    return Drawn(img, [box], ratio, style)


def photo_logo(brand: Brand, pic: Picture) -> Drawn:
    """800 × 800: the related photo, shaded with the brand's dark colour, the monogram and a ring."""
    size, c = LOGO_SIZE, LOGO_SIZE / 2
    img = _cover(pic.image, (size, size))
    opacity, ink, ratio = _shade_for_text(brand.dark, brand.light)
    _veil(img, (0, 0, size, size), brand.dark, opacity)
    d = ImageDraw.Draw(img)
    r = LOGO_SAFE_RADIUS - 10
    d.ellipse((c - r, c - r, c + r, c + r), outline=brand.accent, width=16)
    mono = initials(brand.name)
    f = fit(mono, "black", int(r * 1.15), int(r * 0.9), 420)
    box = _draw_text(d, (c, c), mono, f, ink, "mm")
    return Drawn(img, [box], ratio, "Photo monogram")


# ----------------------------------------------------------------------------------------- banner
def banner(brand: Brand, variant: int) -> Drawn:
    """2560 × 1440; the name and tagline stay inside the centre 1546 × 423 every device shows."""
    w, h = BANNER_SIZE
    x0, y0, x1, y1 = BANNER_SAFE
    inner = (x0 + BANNER_PAD, y0 + BANNER_PAD, x1 - BANNER_PAD, y1 - BANNER_PAD)
    if variant == 1:  # solid dark, accent shapes outside the text area
        img = Image.new("RGB", (w, h), brand.dark)
        d = ImageDraw.Draw(img)
        d.polygon([(0, h), (0, h - 420), (620, h)], fill=brand.accent)
        d.polygon([(w, 0), (w, 420), (w - 620, 0)], fill=brand.accent)
        bg = [brand.dark]
        anchor_x, align = (inner[0] + inner[2]) / 2, "m"
        style = "Bold centre"
    elif variant == 2:  # horizontal gradient, circles at the sides, text left-aligned
        right = readable_mix(brand.dark, brand.accent, 0.45, prefer=brand.light)
        img = _gradient((w, h), brand.dark, right)
        d = ImageDraw.Draw(img, "RGBA")
        ar, ag, ab = _rgb(brand.accent)
        for cx, cy, r in ((180, 300, 340), (2400, 1200, 420), (2300, 180, 160)):
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(ar, ag, ab, 70))
        d.rectangle((inner[0], inner[1] + 10, inner[0] + 14, inner[3] - 10), fill=brand.accent)
        inner = (inner[0] + 44, inner[1], inner[2], inner[3])
        bg = [brand.dark, _mix(brand.dark, right, (inner[2] / w))]
        anchor_x, align = inner[0], "l"
        style = "Gradient left"
    else:  # light canvas with the topic pattern, dark band behind the text
        img = Image.new("RGB", (w, h), brand.light)
        draw_motif(img, brand, (0, y0 - 40, w, y1 + 56), alpha=90)
        d = ImageDraw.Draw(img)
        d.rectangle((0, y0 - 40, w, y1 + 40), fill=brand.dark)
        d.rectangle((0, y1 + 40, w, y1 + 56), fill=brand.accent)
        bg = [brand.dark]
        anchor_x, align = (inner[0] + inner[2]) / 2, "m"
        style = f"Band · {MOTIF_LABEL.get(brand.motif, brand.motif)}"
    return _banner_text(img, brand, inner, bg, anchor_x, align, style)


def photo_banner(brand: Brand, pic: Picture, layout: str) -> Drawn:
    """2560 × 1440 over a related photo. ``centre``: the whole photo shaded, text centred.
    ``band``: the photo stays bright, a shaded band carries the text."""
    w, h = BANNER_SIZE
    x0, y0, x1, y1 = BANNER_SAFE
    inner = (x0 + BANNER_PAD, y0 + BANNER_PAD, x1 - BANNER_PAD, y1 - BANNER_PAD)
    img = _cover(pic.image, (w, h))
    opacity, _ink, _ratio = _shade_for_text(brand.dark, brand.light)
    if layout == "centre":
        _veil(img, (0, 0, w, h), brand.dark, opacity)
        style = "Photo centre"
    else:
        _veil(img, (0, y0 - 40, w, y1 + 40), brand.dark, opacity)
        ImageDraw.Draw(img).rectangle((0, y1 + 40, w, y1 + 56), fill=brand.accent)
        style = "Photo band"
    lo, hi = _mix("#000000", brand.dark, opacity), _mix("#FFFFFF", brand.dark, opacity)
    return _banner_text(img, brand, inner, [lo, hi], (inner[0] + inner[2]) / 2, "m", style)


def _banner_text(
    img: Image.Image,
    brand: Brand,
    inner: tuple[int, int, int, int],
    bg: list[str],
    anchor_x: float,
    align: str,
    style: str,
) -> Drawn:
    iw, ih = inner[2] - inner[0], inner[3] - inner[1]
    d = ImageDraw.Draw(img)
    ink, ratio = text_colour(*bg, prefer=brand.light)
    title = fit(brand.name, "black", iw, int(ih * 0.62), 260)
    boxes: list[tuple[int, int, int, int]] = []
    if brand.tagline:
        tag = fit(brand.tagline, "semibold", iw, int(ih * 0.26), 84)
        t_h = title.getbbox(brand.name)[3] - title.getbbox(brand.name)[1]
        g_h = tag.getbbox(brand.tagline)[3] - tag.getbbox(brand.tagline)[1]
        gap = 24
        top = inner[1] + (ih - (t_h + gap + g_h)) / 2
        boxes.append(_draw_text(d, (anchor_x, top), brand.name, title, ink, f"{align}t"))
        boxes.append(_draw_text(d, (anchor_x, boxes[0][3] + gap), brand.tagline, tag, ink, f"{align}t"))
    else:
        boxes.append(
            _draw_text(d, (anchor_x, (inner[1] + inner[3]) / 2), brand.name, title, ink, f"{align}m")
        )
    return Drawn(img, boxes, ratio, style)


# ------------------------------------------------------- the owner's own banner (owner request 2026-12-19)
TEXT_SHARE = {
    "title": (0.5, "black", 260),
    "subtitle": (0.24, "semibold", 110),
    "small": (0.16, "semibold", 70),
}
LAYOUTS = ("centre", "band", "left")
ALIGN = {"left": "l", "centre": "m", "right": "r"}


@dataclass(frozen=True)
class TextBox:
    """One text box in the banner's visible area: what it says and how big it is."""

    text: str
    size: str = "title"  # title | subtitle | small


def designed_banner(
    brand: Brand, pic: Picture, layout: str, boxes: list[TextBox], align: str = "centre"
) -> Drawn:
    """2560 × 1440 from the photo the owner picked, with their text boxes stacked inside the area every
    device shows (phone 1546 × 423). ``layout``: ``centre`` shades the whole photo, ``band`` only a
    band behind the text, ``left`` shades the photo and sets the text from the left."""
    if layout not in LAYOUTS:
        raise ArtError(f"Choose one of these layouts: {', '.join(LAYOUTS)}.")
    lines = [b for b in boxes if b.text.strip()]
    if not lines or len(lines) > 3:
        raise ArtError("Write 1 to 3 text boxes for the banner.")
    check_drawable(*(b.text for b in lines))
    w, h = BANNER_SIZE
    x0, y0, x1, y1 = BANNER_SAFE
    inner = (x0 + BANNER_PAD, y0 + BANNER_PAD, x1 - BANNER_PAD, y1 - BANNER_PAD)
    img = _cover(pic.image, (w, h))
    opacity, _ink, _ratio = _shade_for_text(brand.dark, brand.light)
    if layout == "band":
        _veil(img, (0, y0 - 40, w, y1 + 40), brand.dark, opacity)
        ImageDraw.Draw(img).rectangle((0, y1 + 40, w, y1 + 56), fill=brand.accent)
    else:
        _veil(img, (0, 0, w, h), brand.dark, opacity)
    side = "left" if layout == "left" else align
    lo, hi = _mix("#000000", brand.dark, opacity), _mix("#FFFFFF", brand.dark, opacity)
    ink, ratio = text_colour(lo, hi, prefer=brand.light)
    d = ImageDraw.Draw(img)
    iw, ih = inner[2] - inner[0], inner[3] - inner[1]
    gap = 20
    room = ih - gap * (len(lines) - 1)
    total_share = sum(TEXT_SHARE.get(b.size, TEXT_SHARE["small"])[0] for b in lines)
    fonts = []
    for b in lines:
        share, weight, start = TEXT_SHARE.get(b.size, TEXT_SHARE["small"])
        fonts.append(fit(b.text.strip(), weight, iw, int(room * share / max(total_share, 1.0)), start))
    heights = [
        f.getbbox(b.text.strip())[3] - f.getbbox(b.text.strip())[1] for f, b in zip(fonts, lines, strict=True)
    ]
    top = inner[1] + (ih - (sum(heights) + gap * (len(lines) - 1))) / 2
    anchor_x = {"left": inner[0], "right": inner[2]}.get(side, (inner[0] + inner[2]) / 2)
    out: list[tuple[int, int, int, int]] = []
    for f, b, hgt in zip(fonts, lines, heights, strict=True):
        out.append(_draw_text(d, (anchor_x, top), b.text.strip(), f, ink, f"{ALIGN.get(side, 'm')}t"))
        top += hgt + gap
    return Drawn(img, out, ratio, f"Your design · {layout}")


def fit_upload(data: bytes, role: str) -> Image.Image:
    """An uploaded design (e.g. made in Canva) fitted to YouTube's size: banner 2560 × 1440 (at least
    2048 × 1152), logo 800 × 800 (at least 98 × 98). Wider or taller files are centre-cropped."""
    Image.MAX_IMAGE_PIXELS = MAX_UPLOAD_PIXELS
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        opened = Image.open(io.BytesIO(data))
        opened.load()
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise ArtError("The file could not be read as an image. Upload a PNG, JPEG or WebP file.") from exc
    img = opened.convert("RGB")
    need, size = ((2048, 1152), BANNER_SIZE) if role == "BANNER" else ((98, 98), (LOGO_SIZE, LOGO_SIZE))
    if img.width < need[0] or img.height < need[1]:
        raise ArtError(
            f"The {role.lower()} must be at least {need[0]} × {need[1]} pixels (this one is "
            f"{img.width} × {img.height}). In Canva, download it at the full size."
        )
    return _cover(img, size)


def add_art(
    db: Session,
    data_dir: Path,
    channel_id: uuid.UUID,
    role: str,
    img: Image.Image,
    rights: Rights,
    *,
    origin: str,
) -> ChannelArt:
    """Store one finished logo or banner as its own batch and make it the channel's pick."""
    asset = add_asset(
        db, data_dir, png(img), mime_type="image/png", kind="IMAGE", origin=origin, rights=rights,
        created_by=("SYSTEM", RENDERER), channel_id=channel_id, width=img.width, height=img.height,
    )  # fmt: skip
    db.execute(
        update(ChannelArt)
        .where(ChannelArt.channel_id == channel_id, ChannelArt.role == role)
        .values(chosen=False)
    )
    row = ChannelArt(
        id=uuid7(), channel_id=channel_id, role=role, batch=_next_batch(db, channel_id, role), variant=1,
        asset_id=asset.id, chosen=True,
    )  # fmt: skip
    db.add(row)
    db.flush()
    return row


def make_designed_banner(
    db: Session,
    data_dir: Path,
    channel_id: uuid.UUID,
    pic: Picture,
    layout: str,
    boxes: list[TextBox],
    align: str = "centre",
) -> ChannelArt:
    """The owner's banner from the photo they picked and their text boxes; it becomes the pick."""
    from tubeforge_agents.discovery import channel_blueprint

    channel = db.get_one(Channel, channel_id)
    strategy = channel_blueprint(db, channel_id)
    brand = brand_from(strategy.blueprint if strategy else {}, channel.name, None)
    progress.report(60, "Drawing your banner")
    drawn = designed_banner(brand, pic, layout, boxes, align)
    return add_art(
        db, data_dir, channel_id, "BANNER", drawn.image,
        _rights({"role": "BANNER", "variant": 1, "style": drawn.style, "palette": brand.palette,
                 "text_contrast": round(drawn.text_contrast, 2), "texts": [b.text for b in boxes],
                 "layout": layout, "align": align, "designed_by": "owner",
                 "photo": {"asset_id": str(pic.asset_id), "credit": pic.credit, "licence": pic.licence,
                           "provider": pic.provider, "search": pic.term}}, photo=pic),
        origin="PROCEDURAL",
    )  # fmt: skip


def add_uploaded_art(
    db: Session, data_dir: Path, channel_id: uuid.UUID, source_asset_id: uuid.UUID, role: str
) -> ChannelArt:
    """A logo or banner the owner made elsewhere (e.g. their free Canva account), fitted to size."""
    if role not in ("LOGO", "BANNER"):
        raise ArtError("Upload a logo or a banner.")
    source = db.get_one(MediaAsset, source_asset_id)
    rights = usable(db, source)
    if rights is None or source.origin != "OWNER_UPLOAD" or rights.rights_basis != "OWNER_CREATED":
        raise ArtError("Only a design you uploaded and confirmed you may use can become your channel art.")
    progress.report(30, f"Fitting your {role.lower()} to YouTube's size")
    img = fit_upload(read_blob(data_dir, source), role)
    return add_art(
        db, data_dir, channel_id, role, img,
        Rights(basis="OWNER_CREATED", licence_name=f"{rights.licence_name} (fitted by TubeForge)",
               commercial_use_allowed=True,
               lineage={"derived_from": str(source.id), "style": "Your upload", "role": role,
                        "made_with": (rights.lineage or {}).get("made_with"),
                        "transform": f"centre-crop to {img.width}×{img.height}", "renderer": RENDERER}),
        origin="OWNER_UPLOAD",
    )  # fmt: skip


# -------------------------------------------------------------------------------------- watermark
def watermark(source: bytes) -> Image.Image:
    """150 × 150 PNG from the owner's logo: trimmed, fitted with a margin, transparent background."""
    Image.MAX_IMAGE_PIXELS = MAX_UPLOAD_PIXELS
    try:
        with Image.open(io.BytesIO(source)) as probe:
            probe.verify()
        opened = Image.open(io.BytesIO(source))
        opened.load()
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise ArtError(
            "The logo file could not be read as an image. Upload a PNG, JPEG or WebP file."
        ) from exc
    img: Image.Image = opened.convert("RGBA")
    bbox = img.getchannel("A").getbbox()
    if bbox:
        img = img.crop(bbox)
    margin = 6
    img.thumbnail((WATERMARK_SIZE - 2 * margin, WATERMARK_SIZE - 2 * margin), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (WATERMARK_SIZE, WATERMARK_SIZE), (0, 0, 0, 0))
    out.paste(img, ((WATERMARK_SIZE - img.width) // 2, (WATERMARK_SIZE - img.height) // 2), img)
    return out


def png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# ---------------------------------------------------------------------------------------- pipeline
def _rights(lineage: dict[str, Any], photo: Picture | None = None) -> Rights:
    used = f"; photo: {photo.credit} ({photo.licence})" if photo else ""
    return Rights(
        basis="SYSTEM_GENERATED",
        licence_name=f"Drawn by TubeForge from your blueprint{used}; font Source Sans Pro (SIL OFL 1.1)",
        licence_url=FONT["licence_url"],
        commercial_use_allowed=True,
        lineage={"renderer": RENDERER, "font": FONT, **lineage},
    )


def _next_batch(db: Session, channel_id: uuid.UUID, role: str) -> int:
    current = db.scalar(
        select(func.coalesce(func.max(ChannelArt.batch), 0)).where(
            ChannelArt.channel_id == channel_id, ChannelArt.role == role
        )
    )
    return int(current or 0) + 1


def _plan(brand: Brand, pictures: list[Picture]) -> list[tuple[str, Any, Picture | None]]:
    """What to draw: 3 logos and 3 banners. With related photos, banners 1–2 are drawn over them and
    logo 3 too; the rest stay drawn (with the topic pattern), so there is always a choice."""
    a = pictures[0] if pictures else None
    b = pictures[1] if len(pictures) > 1 else a
    logos: list[tuple[str, Any, Picture | None]] = [
        ("LOGO", lambda: logo(brand, 1), None),
        ("LOGO", lambda: logo(brand, 2), None),
        ("LOGO", (lambda: photo_logo(brand, a)) if a else (lambda: logo(brand, 3)), a),
    ]
    if a is not None and b is not None:
        banners: list[tuple[str, Any, Picture | None]] = [
            ("BANNER", lambda: photo_banner(brand, a, "centre"), a),
            ("BANNER", lambda: photo_banner(brand, b, "band"), b),
            ("BANNER", lambda: banner(brand, 3), None),
        ]
    else:
        banners = [("BANNER", (lambda v=v: banner(brand, v)), None) for v in range(1, VARIANTS + 1)]
    return logos + banners


def generate_channel_art(
    db: Session,
    data_dir: Path,
    channel_id: uuid.UUID,
    *,
    tagline: str | None = None,
    colours: list[str] | None = None,
    pictures: list[Picture] | None = None,
) -> list[ChannelArt]:
    """3 logos and 3 banners, each a PROCEDURAL asset with rights: from the channel's blueprint, or,
    for a channel without one (a new or hand-added channel, owner request 2026-12-19), from the colours
    the owner chose (else a calm default palette) and the channel's name. ``pictures`` are related free
    stock photos (already stored with their rights) for the photo designs (ADR-0046)."""
    from tubeforge_agents.discovery import channel_blueprint

    channel = db.get_one(Channel, channel_id)
    strategy = channel_blueprint(db, channel_id)
    blueprint: dict[str, Any] = (
        strategy.blueprint
        if strategy is not None
        else {"brand": {"palette": [{"hex": c} for c in (colours or [])]}}
    )
    brand = brand_from(blueprint, channel.name, tagline)
    check_drawable(brand.name, brand.tagline)
    rows: list[ChannelArt] = []
    plan = _plan(brand, pictures or [])
    batches = {role: _next_batch(db, channel_id, role) for role in ("LOGO", "BANNER")}
    counts = {"LOGO": 0, "BANNER": 0}
    for role, draw, pic in plan:
        counts[role] += 1
        variant = counts[role]
        progress.report(5 + 90 * len(rows) // len(plan), f"Drawing {role.lower()} {variant} of {VARIANTS}")
        drawn: Drawn = draw()
        data = png(drawn.image)
        photo = (
            {"asset_id": str(pic.asset_id), "credit": pic.credit, "licence": pic.licence,
             "provider": pic.provider, "search": pic.term}
            if pic else None
        )  # fmt: skip
        asset = add_asset(
            db,
            data_dir,
            data,
            mime_type="image/png",
            kind="IMAGE",
            origin="PROCEDURAL",
            rights=_rights(
                {
                    "role": role,
                    "variant": variant,
                    "style": drawn.style,
                    "blueprint_strategy_id": str(strategy.id) if strategy else None,
                    "palette": brand.palette,
                    "motif": brand.motif,
                    "text_contrast": round(drawn.text_contrast, 2),
                    "blueprint_fonts": blueprint.get("brand", {}).get("fonts", []),
                    "tagline": brand.tagline if role == "BANNER" else None,
                    "photo": photo,
                },
                photo=pic,
            ),
            created_by=("SYSTEM", RENDERER),
            channel_id=channel_id,
            width=drawn.image.width,
            height=drawn.image.height,
        )
        row = ChannelArt(
            id=uuid7(),
            channel_id=channel_id,
            role=role,
            batch=batches[role],
            variant=variant,
            asset_id=asset.id,
            strategy_id=strategy.id if strategy else None,
        )
        db.add(row)
        rows.append(row)
    db.flush()
    _pick_first_if_none(db, channel_id, strategy.id if strategy else None, rows)
    return rows


def _pick_first_if_none(
    db: Session, channel_id: uuid.UUID, strategy_id: uuid.UUID | None, rows: list[ChannelArt]
) -> None:
    """Choose design 1 of each new batch when no logo/banner from this blueprint is chosen yet, so the
    setup kit is complete straight away (owner request 2026-12-14). A pick the owner made for the same
    blueprint is kept; the owner can choose another at any time."""
    for role in ("LOGO", "BANNER"):
        kept = db.scalar(
            select(ChannelArt.id).where(
                ChannelArt.channel_id == channel_id,
                ChannelArt.role == role,
                ChannelArt.chosen.is_(True),
                ChannelArt.strategy_id == strategy_id
                if strategy_id is not None
                else ChannelArt.strategy_id.is_(None),
            )
        )
        first = next((r for r in rows if r.role == role and r.variant == 1), None)
        if kept is not None or first is None:
            continue
        db.execute(
            update(ChannelArt)
            .where(ChannelArt.channel_id == channel_id, ChannelArt.role == role)
            .values(chosen=False)
        )
        first.chosen = True
    db.flush()


def make_watermark(
    db: Session, data_dir: Path, channel_id: uuid.UUID, source_asset_id: uuid.UUID
) -> ChannelArt:
    """150 × 150 watermark from the owner's uploaded brand logo; it becomes the channel's watermark."""
    source = db.get_one(MediaAsset, source_asset_id)
    rights = usable(db, source)
    if rights is None or source.origin != "OWNER_UPLOAD" or rights.rights_basis != "OWNER_CREATED":
        raise ArtError(
            "The watermark can only be made from your own logo file, uploaded with its rights record."
        )
    progress.report(20, "Fitting your logo into 150 × 150")
    img = watermark(read_blob(data_dir, source))
    asset = add_asset(
        db,
        data_dir,
        png(img),
        mime_type="image/png",
        kind="IMAGE",
        origin="OWNER_UPLOAD",
        rights=Rights(
            basis="OWNER_CREATED",
            licence_name="Your own brand logo (resized by TubeForge)",
            commercial_use_allowed=True,
            lineage={
                "derived_from": str(source.id),
                "transform": "trim, fit 150×150, transparent",
                "renderer": RENDERER,
            },
        ),
        created_by=("SYSTEM", RENDERER),
        channel_id=channel_id,
        width=WATERMARK_SIZE,
        height=WATERMARK_SIZE,
    )
    db.execute(
        update(ChannelArt)
        .where(ChannelArt.channel_id == channel_id, ChannelArt.role == "WATERMARK")
        .values(chosen=False)
    )
    row = ChannelArt(
        id=uuid7(),
        channel_id=channel_id,
        role="WATERMARK",
        batch=_next_batch(db, channel_id, "WATERMARK"),
        variant=1,
        asset_id=asset.id,
        chosen=True,
    )
    db.add(row)
    db.flush()
    return row
