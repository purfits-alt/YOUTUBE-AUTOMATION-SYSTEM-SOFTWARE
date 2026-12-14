"""Generate the SEMRS brand kit (owner request 2026-12-14, ADR-0044).

Run: uv run python tools/gen_brand_kit.py  -> brand-kits/semrs/

A static pack of files only: colours and motion tokens, the S-mark and wordmark, app icons for
semrs.com, the SEMRS theme, SEMRS plugins, SEMRS Connect and SEMRS Authenticator, 24 UI icons,
Lottie animations, the caption style with a sample, and the bundled Noto emoji set. The owner copies
the files into the SEMRS products by hand; nothing here is code those products run or a connection to
them. Every shape is drawn from one description into both SVG (for the web) and PNG (for TubeForge's
library and for apps), so the two always match. A test re-generates the text files and fails if the
committed kit is stale.
"""

# ruff: noqa: E501  (the icon table and the README text read better unwrapped)
from __future__ import annotations

import json
import math
import shutil
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw
from tubeforge_media.channel_art import font
from tubeforge_media.render import style

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_lottie as lot

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "brand-kits" / "semrs"
NAME = "SEMRS"
VERSION = "1.0.0"

#: Calm, premium: deep navy, a warm gold accent, ivory light; plus quiet status colours.
COLOURS: dict[str, str] = {
    "navy": "#0B1B33",
    "midnight": "#12284A",
    "slate": "#5B6B82",
    "mist": "#C9D2DE",
    "ivory": "#F7F4EC",
    "white": "#FFFFFF",
    "gold": "#C9A227",
    "gold-light": "#E7C873",
    "success": "#2E9E6B",
    "warning": "#D98E1F",
    "danger": "#C8454B",
    "info": "#3A7BD5",
}
MOTION: dict[str, Any] = {
    "duration": {"fast": "150ms", "base": "250ms", "slow": "400ms", "reveal": "700ms"},
    "easing": {
        "standard": "cubic-bezier(0.4, 0, 0.2, 1)",
        "luxury": "cubic-bezier(0.22, 1, 0.36, 1)",
        "enter": "cubic-bezier(0, 0, 0.2, 1)",
        "exit": "cubic-bezier(0.4, 0, 1, 1)",
    },
    "rules": [
        "Move little and slowly: fades and small rises (8–12 px), never bounces except the emoji pop.",
        "Respect prefers-reduced-motion: show the final state at once.",
    ],
}
FONT = {
    "family": "Source Sans 3",
    "fallback": "'Source Sans 3', 'Source Sans Pro', 'Segoe UI', system-ui, sans-serif",
    "licence": "SIL Open Font License 1.1",
    "url": "https://github.com/adobe-fonts/source-sans",
}
PRODUCTS: dict[str, tuple[str, str]] = {
    "semrs-com": ("semrs.com", "globe"),
    "semrs-theme": ("SEMRS Theme", "palette"),
    "semrs-plugins": ("SEMRS Plugins", "plug"),
    "semrs-connect": ("SEMRS Connect", "link"),
    "semrs-authenticator": ("SEMRS Authenticator", "shield-key"),
}


# ------------------------------------------------------------------------------------ shapes
@dataclass(frozen=True)
class Line:
    pts: tuple[tuple[float, float], ...]
    closed: bool = False


@dataclass(frozen=True)
class Circle:
    cx: float
    cy: float
    r: float
    filled: bool = False


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float
    r: float = 0.0
    filled: bool = False


Shape = Line | Circle | Box


def arc(cx: float, cy: float, r: float, a0: float, a1: float, n: int = 24) -> list[tuple[float, float]]:
    """Points on a circle from angle a0 to a1 (degrees, maths direction, y pointing down)."""
    return [
        (round(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), 3),
         round(cy - r * math.sin(math.radians(a0 + (a1 - a0) * i / n)), 3))
        for i in range(n + 1)
    ]  # fmt: skip


def s_curve(size: float = 24) -> list[tuple[float, float]]:
    """The S of the mark: two arcs meeting in the middle (on a ``size`` grid)."""
    k = size / 24
    top = arc(12 * k, 9 * k, 4.2 * k, 30, 270)
    bottom = arc(12 * k, 17.4 * k, 4.2 * k, 90, -150)
    return top + bottom[1:]


def L(*pts: tuple[float, float], closed: bool = False) -> Line:  # noqa: N802 - table helper
    return Line(tuple(pts), closed)


#: 24 UI icons on a 24-unit grid, drawn with a 2-unit round stroke.
ICONS: dict[str, list[Shape]] = {
    "home": [L((3, 11), (12, 3), (21, 11)), L((5, 9.5), (5, 21), (19, 21), (19, 9.5)), L((10, 21), (10, 15), (14, 15), (14, 21))],
    "search": [Circle(10.5, 10.5, 6.5), L((15.5, 15.5), (21, 21))],
    "user": [Circle(12, 8, 4), Line(tuple(arc(12, 21, 7, 180, 0)))],
    "users": [Circle(9, 8, 3.5), Line(tuple(arc(9, 20, 6, 180, 0))), L((15.5, 4.8), (17.5, 5.5), (18.5, 8), (17.5, 10.5), (15.5, 11.2)), L((19, 14.5), (21.5, 17), (21.5, 20))],
    "settings": [L((4, 6), (20, 6)), L((4, 12), (20, 12)), L((4, 18), (20, 18)), Circle(9, 6, 2, True), Circle(15, 12, 2, True), Circle(8, 18, 2, True)],
    "bell": [L((6, 17), (6, 11), (7, 7.5), (9.5, 5), (12, 4.3), (14.5, 5), (17, 7.5), (18, 11), (18, 17)), L((4, 17), (20, 17)), L((10, 20.5), (14, 20.5))],
    "lock": [Box(5, 11, 14, 10, 2), Line(tuple(arc(12, 11, 4, 180, 0, 12))), L((8, 11), (8, 8.5)), L((16, 11), (16, 8.5)), L((12, 15), (12, 17))],
    "key": [Circle(7.5, 14.5, 4), L((10.5, 11.5), (20, 2)), L((16.5, 5.5), (19, 8)), L((14, 8), (16, 10))],
    "shield-check": [L((12, 3), (20, 6), (20, 12), (18, 16.5), (12, 21), (6, 16.5), (4, 12), (4, 6), closed=True), L((8.5, 12), (11, 14.5), (15.5, 9.5))],
    "shield-key": [L((12, 3), (20, 6), (20, 12), (18, 16.5), (12, 21), (6, 16.5), (4, 12), (4, 6), closed=True), Circle(12, 10, 2.2), L((12, 12.2), (12, 16.5)), L((12, 14.5), (14, 14.5))],
    "link": [Box(2.5, 8.5, 10, 7, 3.5), Box(11.5, 8.5, 10, 7, 3.5), L((9, 12), (15, 12))],
    "globe": [Circle(12, 12, 9), L((3, 12), (21, 12)), L((12, 3), (8.5, 7), (7.5, 12), (8.5, 17), (12, 21)), L((12, 3), (15.5, 7), (16.5, 12), (15.5, 17), (12, 21))],
    "palette": [Line(tuple(arc(12, 12, 9, 300, 20, 30))), L((16.2, 19.9), (15, 17.5), (16.5, 15.5), (19.5, 15.4), (20.5, 14.9)), Circle(8, 10, 1.3, True), Circle(12, 7, 1.3, True), Circle(16, 10, 1.3, True)],
    "plug": [L((9, 3), (9, 8)), L((15, 3), (15, 8)), L((6, 8), (18, 8), (18, 11), (16.5, 14.5), (12, 16), (7.5, 14.5), (6, 11), closed=True), L((12, 16), (12, 21))],
    "smartphone": [Box(6.5, 2.5, 11, 19, 2.5), L((10.5, 18.5), (13.5, 18.5))],
    "download": [L((12, 3), (12, 15)), L((7, 10), (12, 15), (17, 10)), L((4, 20), (20, 20))],
    "upload": [L((12, 15), (12, 3)), L((7, 8), (12, 3), (17, 8)), L((4, 20), (20, 20))],
    "check": [L((4.5, 12.5), (9.5, 17.5), (19.5, 6.5))],
    "close": [L((6, 6), (18, 18)), L((18, 6), (6, 18))],
    "plus": [L((12, 5), (12, 19)), L((5, 12), (19, 12))],
    "play": [L((8, 5), (19, 12), (8, 19), closed=True)],
    "chart": [L((4, 20), (20, 20)), L((7, 20), (7, 13)), L((12, 20), (12, 8)), L((17, 20), (17, 4))],
    "mail": [Box(3, 5.5, 18, 13, 2), L((3.5, 7), (12, 13), (20.5, 7))],
    "calendar": [Box(3.5, 5, 17, 15.5, 2), L((3.5, 10), (20.5, 10)), L((8, 3), (8, 7)), L((16, 3), (16, 7))],
    "star": [L(*[(round(12 + (9 if i % 2 == 0 else 4) * math.sin(math.radians(36 * i)), 3), round(12.5 - (9 if i % 2 == 0 else 4) * math.cos(math.radians(36 * i)), 3)) for i in range(10)], closed=True)],
    "sparkle": [L((12, 3), (13.6, 10.4), (21, 12), (13.6, 13.6), (12, 21), (10.4, 13.6), (3, 12), (10.4, 10.4), closed=True)],
}  # fmt: skip
assert len(ICONS) >= 24


# ------------------------------------------------------------------------------------ render
def svg(shapes: Sequence[Shape], *, size: int = 24, colour: str = "currentColor", stroke: float = 2,
        background: str | None = None, radius: float = 0, scale: float = 1.0, offset: float = 0.0,
        title: str = "") -> str:  # fmt: skip
    """One SVG document: the shapes (24-unit grid) scaled into a ``size`` box."""
    k = scale
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 {size} {size}" role="img" aria-label="{title}">',
        f"<title>{title}</title>",
    ]
    if background:
        out.append(f'<rect width="{size}" height="{size}" rx="{radius}" fill="{background}"/>')
    sw = round(stroke * k, 3)
    attrs = (
        f'fill="none" stroke="{colour}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"'
    )

    def p(v: float) -> str:
        return f"{round(v * k + offset, 3):g}"

    for s in shapes:
        if isinstance(s, Line):
            pts = " ".join(f"{p(x)},{p(y)}" for x, y in s.pts)
            tag = "polygon" if s.closed else "polyline"
            out.append(f'<{tag} points="{pts}" {attrs}/>')
        elif isinstance(s, Circle):
            body = f'cx="{p(s.cx)}" cy="{p(s.cy)}" r="{round(s.r * k, 3):g}"'
            out.append(f'<circle {body} fill="{colour}"/>' if s.filled else f"<circle {body} {attrs}/>")
        else:
            body = (f'x="{p(s.x)}" y="{p(s.y)}" width="{round(s.w * k, 3):g}" height="{round(s.h * k, 3):g}" '
                    f'rx="{round(s.r * k, 3):g}"')  # fmt: skip
            out.append(f'<rect {body} fill="{colour}"/>' if s.filled else f"<rect {body} {attrs}/>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def png(shapes: Sequence[Shape], path: Path, *, size: int, colour: str, stroke: float = 2,
        background: str | None = None, radius: float = 0, scale: float = 1.0, offset: float = 0.0) -> Path:  # fmt: skip
    """The same drawing as :func:`svg`, as a PNG (drawn 4× larger, then reduced for smooth edges)."""
    ss = 4
    img = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if background:
        d.rounded_rectangle((0, 0, size * ss - 1, size * ss - 1), radius=int(radius * ss), fill=background)
    k = scale * ss
    w = max(1, round(stroke * k))

    def p(x: float, y: float) -> tuple[float, float]:
        return (x * k + offset * ss, y * k + offset * ss)

    def dot(x: float, y: float) -> None:
        d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=colour)

    for s in shapes:
        if isinstance(s, Line):
            pts = [p(x, y) for x, y in s.pts] + ([p(*s.pts[0])] if s.closed else [])
            d.line(pts, fill=colour, width=w, joint="curve")
            for x, y in pts:
                dot(x, y)
        elif isinstance(s, Circle):
            cx, cy = p(s.cx, s.cy)
            r = s.r * k
            if s.filled:
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=colour)
            else:
                d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=colour, width=w)
        else:
            x, y = p(s.x, s.y)
            box = (x, y, x + s.w * k, y + s.h * k)
            if s.filled:
                d.rounded_rectangle(box, radius=s.r * k, fill=colour)
            else:
                d.rounded_rectangle(box, radius=s.r * k, outline=colour, width=w)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.resize((size, size), Image.Resampling.LANCZOS).save(path, format="PNG")
    return path


# ------------------------------------------------------------------------------------ pieces
MARK = [Line(tuple(s_curve()))]


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def tokens() -> None:
    write(OUT / "tokens" / "colors.json", json.dumps(COLOURS, indent=2) + "\n")
    write(OUT / "tokens" / "motion.json", json.dumps(MOTION, indent=2) + "\n")
    css = [":root {"]
    css += [f"  --semrs-{k}: {v};" for k, v in COLOURS.items()]
    css += [f"  --semrs-duration-{k}: {v};" for k, v in MOTION["duration"].items()]
    css += [f"  --semrs-ease-{k}: {v};" for k, v in MOTION["easing"].items()]
    css += [
        f"  --semrs-font: {FONT['fallback']};",
        "  --semrs-radius: 12px;",
        "  --semrs-bg: var(--semrs-ivory);",
        "  --semrs-fg: var(--semrs-navy);",
        "  --semrs-accent: var(--semrs-gold);",
        "}",
        "@media (prefers-color-scheme: dark) {",
        "  :root { --semrs-bg: var(--semrs-navy); --semrs-fg: var(--semrs-ivory); --semrs-accent: var(--semrs-gold-light); }",
        "}",
        "/* Captions: white words with a soft shadow; the spoken word lit in gold (TubeForge ADR-0043). */",
        ".semrs-caption { font-family: var(--semrs-font); font-weight: 700; color: #fff;",
        "  text-shadow: 0 2px 6px rgba(0, 0, 0, 0.6); -webkit-text-stroke: 1px rgba(0, 0, 0, 0.35); }",
        ".semrs-caption .lit { color: var(--semrs-gold-light); }",
        ".semrs-caption .emoji { display: inline-block; animation: semrs-pop var(--semrs-duration-slow) var(--semrs-ease-luxury); }",
        "@keyframes semrs-pop { 0% { transform: scale(0.55); } 60% { transform: scale(1.18); } 100% { transform: scale(1); } }",
        ".semrs-rise { animation: semrs-rise var(--semrs-duration-slow) var(--semrs-ease-luxury) both; }",
        "@keyframes semrs-rise { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: none; } }",
        "@media (prefers-reduced-motion: reduce) { .semrs-caption .emoji, .semrs-rise { animation: none; } }",
    ]  # fmt: skip
    write(OUT / "tokens" / "tokens.css", "\n".join(css) + "\n")


def logos() -> None:
    navy, gold, ivory = COLOURS["navy"], COLOURS["gold"], COLOURS["ivory"]
    k = 512 / 24
    write(OUT / "logo" / "semrs-mark.svg",
          svg(MARK, size=512, colour=gold, stroke=2.6, background=navy, radius=112, scale=k, title=NAME))  # fmt: skip
    png(
        MARK,
        OUT / "logo" / "semrs-mark.png",
        size=512,
        colour=gold,
        stroke=2.6,
        background=navy,
        radius=112,
        scale=k,
    )
    write(OUT / "logo" / "semrs-mark-mono.svg", svg(MARK, size=512, stroke=2.6, scale=k, title=NAME))
    # wordmark: the mark and the name (SVG text in the brand font; the PNG is exact)
    for theme, (bg, fg) in {"light": (ivory, navy), "dark": (navy, ivory)}.items():
        mark = svg(MARK, size=160, colour=gold, stroke=2.6, scale=160 / 24, title="")
        inner = "\n".join(mark.splitlines()[2:-1])
        doc = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="160" viewBox="0 0 640 160" '
            f'role="img" aria-label="{NAME}">\n<title>{NAME}</title>\n'
            f'<rect width="640" height="160" fill="{bg}"/>\n{inner}\n'
            f'<text x="176" y="108" font-family="{FONT["fallback"]}" font-weight="700" font-size="84" '
            f'letter-spacing="6" fill="{fg}">{NAME}</text>\n</svg>\n'
        )
        write(OUT / "logo" / f"semrs-wordmark-{theme}.svg", doc)
        img = Image.new("RGBA", (640, 160), bg)
        tmp = OUT / "logo" / ".mark.png"
        png(MARK, tmp, size=160, colour=gold, stroke=2.6, scale=160 / 24)
        with Image.open(tmp) as m:
            img.alpha_composite(m.convert("RGBA"))
        tmp.unlink()
        ImageDraw.Draw(img).text((176, 108), " ".join(NAME), font=font("bold", 84), fill=fg, anchor="ls")
        img.save(OUT / "logo" / f"semrs-wordmark-{theme}.png", format="PNG")


def icons() -> None:
    for name, shapes in ICONS.items():
        write(OUT / "icons" / f"{name}.svg", svg(shapes, title=name.replace("-", " ")))
        png(shapes, OUT / "icons" / "png" / f"{name}.png", size=96, colour=COLOURS["navy"], scale=4)


def products() -> None:
    navy, gold = COLOURS["navy"], COLOURS["gold"]
    for key, (label, icon) in PRODUCTS.items():
        shapes = ICONS[icon]
        write(OUT / "products" / f"{key}.svg",
              svg(shapes, size=512, colour=gold, stroke=1.6, background=navy, radius=112, scale=14, offset=88, title=label))  # fmt: skip
        png(shapes, OUT / "products" / f"{key}.png", size=512, colour=gold, stroke=1.6, background=navy,
            radius=112, scale=14, offset=88)  # fmt: skip


def captions() -> None:
    spec = {
        "font": FONT["family"],
        "weight": 700,
        "text": COLOURS["white"],
        "lit": COLOURS["gold-light"],
        "shadow": "0 2px 6px rgba(0,0,0,0.6)",
        "lines": 2,
        "position": "bottom centre; on vertical video above the platform's buttons",
        "emoji": "key moments only: a clear word match, at most one every 15 s; pops in (0.55 → 1.18 → 1)",
        "timing": "each word lit while it is spoken",
    }
    write(OUT / "captions" / "caption-style.json", json.dumps(spec, indent=2) + "\n")
    lit = tuple(int(COLOURS["gold-light"][i : i + 2], 16) for i in (1, 3, 5))
    sample = style.draw_state("Your accounts stay safe\nwith one secure code", (1280, 720),
                              OUT / "captions" / ".state.png", lit=2, colour=lit, emoji="1f4a1")  # fmt: skip
    bg = Image.new("RGBA", (1280, 720), COLOURS["midnight"])
    with Image.open(sample) as s:
        bg.alpha_composite(s.convert("RGBA"))
    sample.unlink()
    bg.convert("RGB").save(OUT / "captions" / "caption-sample.png", format="PNG")


def emoji() -> None:
    target = OUT / "emoji"
    target.mkdir(parents=True, exist_ok=True)
    for f in sorted(style.EMOJI_DIR.iterdir()):
        if f.suffix == ".png" or f.name in ("LICENSE", "SHA256SUMS"):
            shutil.copyfile(f, target / f.name)
    words = {code: list(stems) for stems, code in style.EMOJI_WORDS}
    write(target / "emoji-words.json", json.dumps(words, indent=2) + "\n")


def motion() -> None:
    g = [int(COLOURS["gold"][i : i + 2], 16) / 255 for i in (1, 3, 5)] + [1]
    n = [int(COLOURS["navy"][i : i + 2], 16) / 255 for i in (1, 3, 5)] + [1]
    s_pts = [[round(x * 4 - 48, 2), round(y * 4 - 52, 2)] for x, y in s_curve()]
    trim = {"ty": "tm", "s": lot.static(0), "e": lot.anim((0, [0]), (36, [100])), "o": lot.static(0), "m": 1}
    reveal = lot.doc("semrs-logo-reveal", 60, [
        lot.layer(1, "S", lot.transform([60, 60], o=lot.anim((0, [0]), (10, [100]))),
                  [lot.group(lot.path(s_pts), lot.stroke(g, 10), trim)], 60),
        lot.layer(2, "tile", lot.transform([60, 60], s=lot.anim((0, [80, 80, 100]), (24, [100, 100, 100])),
                                           o=lot.anim((0, [0]), (12, [100]))),
                  [lot.group(lot.rect(112, 112, 26), lot.fill(n))], 60),
    ])  # fmt: skip
    spin = {"a": 1, "k": [{"t": 0, "s": [0]}, {"t": 45, "s": [360]}]}
    loader = lot.doc("semrs-loader", 45, [
        lot.layer(1, "arc", lot.transform([60, 60], r=spin),
                  [lot.group(lot.ellipse(64), lot.stroke(g, 7),
                             {"ty": "tm", "s": lot.static(0), "e": lot.static(30), "o": lot.static(0), "m": 1})], 45),
        lot.layer(2, "ring", lot.transform([60, 60]), [lot.group(lot.ellipse(64), lot.stroke(n, 7))], 45),
    ])  # fmt: skip
    tick = [[-20, 2], [-6, 16], [22, -14]]
    success = lot.doc("semrs-success", 45, [
        lot.layer(1, "tick", lot.transform([60, 60]),
                  [lot.group(lot.path(tick), lot.stroke([1, 1, 1, 1], 9),
                             {"ty": "tm", "s": lot.static(0), "e": lot.anim((10, [0]), (30, [100])), "o": lot.static(0), "m": 1})], 45),
        lot.layer(2, "disc", lot.transform([60, 60], s=lot.anim((0, [0, 0, 100]), (14, [108, 108, 100]), (22, [100, 100, 100]))),
                  [lot.group(lot.ellipse(84), lot.fill(g))], 45),
    ])  # fmt: skip
    pulse = lot.doc("semrs-secure-pulse", 60, [
        lot.layer(1, "shield", lot.transform([60, 60]),
                  [lot.group(lot.path([[0, -30], [26, -20], [26, 2], [18, 18], [0, 32], [-18, 18], [-26, 2], [-26, -20]], closed=True), lot.fill(n))], 60),
        lot.layer(2, "ring", lot.transform([60, 60], s=lot.anim((0, [70, 70, 100]), (45, [140, 140, 100])), o=lot.anim((0, [80]), (45, [0]))),
                  [lot.group(lot.ellipse(80), lot.stroke(g, 4))], 60),
    ])  # fmt: skip
    for doc in (reveal, loader, success, pulse):
        write(OUT / "motion" / f"{doc['nm']}.json", json.dumps(doc, separators=(",", ":")) + "\n")


README = """# SEMRS brand kit {version}

Made with TubeForge (`tools/gen_brand_kit.py`, ADR-0044). **A pack of static files only:** copy what
you need into semrs.com, the SEMRS theme and plugins, SEMRS Connect and SEMRS Authenticator. Nothing
here connects to, or runs inside, those products.

| Folder | What | Use it for |
|---|---|---|
| `tokens/` | `colors.json`, `motion.json`, `tokens.css` (CSS variables, light/dark, caption and motion classes) | every web product: load `tokens.css` first |
| `logo/` | S-mark (`semrs-mark.svg/.png`, mono), wordmark light/dark | site header, app splash, favicon (mark) |
| `products/` | app icons 512 px: {products} | store listings, launchers, admin menus |
| `icons/` | {icons} UI icons, 24-unit grid, 2 px round stroke (`currentColor`); PNG 96 px in `icons/png/` | buttons, menus, settings |
| `motion/` | Lottie: logo reveal, loader, success, secure pulse | splash, loading, confirmations (Authenticator) |
| `captions/` | caption style + sample | videos and in-app tips |
| `emoji/` | 30 Noto Emoji (OFL-1.1, see `emoji/LICENSE`) and the words that call them | captions at key moments only |

**Colours:** navy `{navy}` (main), gold `{gold}` (accent, sparingly), ivory `{ivory}` (light background),
slate `{slate}` (secondary text). Gold on navy and navy on ivory pass WCAG AA for large text and icons.

**Font:** {font} (SIL OFL 1.1, {font_url}). SVG wordmarks use it as text; the PNGs are exact.

**Motion:** small, slow and soft — the `luxury` easing `{luxury}`, 250–400 ms; turn animations off
for people who ask for reduced motion.

**Ownership:** the SEMRS artwork is the owner's own; the emoji pictures are Google's Noto Emoji under
the SIL Open Font License 1.1.
"""


def readme() -> None:
    write(
        OUT / "README.md",
        README.format(
            version=VERSION,
            products=", ".join(label for label, _ in PRODUCTS.values()),
            icons=len(ICONS),
            navy=COLOURS["navy"],
            gold=COLOURS["gold"],
            ivory=COLOURS["ivory"],
            slate=COLOURS["slate"],
            font=FONT["family"],
            font_url=FONT["url"],
            luxury=MOTION["easing"]["luxury"],
        ),
    )


def main(out: Path | None = None) -> Path:
    global OUT
    if out is not None:
        OUT = out
    tokens()
    logos()
    icons()
    products()
    captions()
    emoji()
    motion()
    readme()
    return OUT


if __name__ == "__main__":
    print(main())
