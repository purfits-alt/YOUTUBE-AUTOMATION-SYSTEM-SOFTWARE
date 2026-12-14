"""The look of captions drawn on the picture: words lit up as they are spoken, and an emoji at key
moments (owner request 2026-12-14, ADR-0043).

* **Word highlight.** A caption shows its two short lines in white with a soft shadow (no box); the
  word being spoken is drawn in the highlight colour. The narration has no word timings, so each
  caption's time is shared between its words by their length (a long word is said for longer); the
  caption itself is already laid on the measured speech, so the highlight stays on the voice.
* **Emojis at key moments only.** A caption gets an emoji when one of its words clearly matches the
  list below, at most one every :data:`EMOJI_GAP_S` seconds. The emoji pops in beside the caption
  (small → a little too big → its size) and stays while the caption is shown. The pictures are
  Google's Noto Emoji (v2.047, SIL Open Font License 1.1, ``assets/emoji/LICENSE``), bundled with
  TubeForge like its fonts, so no file is downloaded at render time.

Everything here is drawn with Pillow into transparent PNGs; the renderer shows them in order.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from tubeforge_media.channel_art import fit

EMOJI_DIR = Path(__file__).resolve().parent.parent / "assets" / "emoji"
EMOJI_GAP_S = 15.0  # key moments only: at most one emoji in this many seconds
EMOJI_FIRST_S = 2.0  # never on the very first words of the video
POP = ((0.07, 0.55), (0.07, 1.18), (0.06, 1.05))  # (seconds, scale) before the emoji rests at 1.0
GOLD = (255, 205, 80)
WHITE = (255, 255, 255)

#: Word stems → Noto emoji file (codepoint). Checked in order; the first match wins.
EMOJI_WORDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("money", "cash", "dollar", "rupee", "salary", "income", "rich", "profit", "earn"), "1f4b0"),
    (("spend", "spent", "expensive", "cost", "bill", "debt", "loan"), "1f4b8"),
    (("luxury", "premium", "diamond", "gem", "valuable"), "1f48e"),
    (("king", "queen", "best", "champion", "winner", "win"), "1f451"),
    (("laugh", "funny", "joke", "hilarious", "lol"), "1f602"),
    (("shock", "surpris", "unbeliev", "insane", "crazy"), "1f62e"),
    (("mind-blow", "mindblow", "blew", "blown"), "1f92f"),
    (("scary", "afraid", "fear", "terrif", "panic"), "1f631"),
    (("warning", "careful", "danger", "risk", "mistake", "avoid", "never"), "26a0"),
    (("idea", "tip", "trick", "secret", "hack"), "1f4a1"),
    (("love", "heart", "favourite", "favorite"), "2764"),
    (("fire", "hot", "trend", "viral"), "1f525"),
    (("rocket", "launch", "fast", "boost", "skyrocket"), "1f680"),
    (("grow", "growth", "increase", "rise", "up"), "1f4c8"),
    (("drop", "fall", "decrease", "loss", "lost", "down"), "1f4c9"),
    (("time", "minute", "hour", "deadline", "late", "clock"), "23f0"),
    (("brain", "smart", "learn", "study", "memory", "focus"), "1f9e0"),
    (("strong", "strength", "power", "workout", "muscle"), "1f4aa"),
    (("sleep", "tired", "bed", "night", "asleep"), "1f634"),
    (("sad", "cry", "tears", "sorry"), "1f622"),
    (("think", "why", "wonder", "question", "how"), "1f914"),
    (("look", "watch", "see", "notice", "eye"), "1f440"),
    (("cool", "easy", "simple", "relax"), "1f60e"),
    (("goal", "target", "aim", "exactly", "perfect"), "1f3af"),
    (("correct", "right", "done", "yes", "works", "proven"), "2705"),
    (("wrong", "fail", "myth", "false", "no"), "274c"),
    (("party", "celebrat", "congrat", "finally"), "1f389"),
    (("star", "amazing", "incredible", "awesome"), "2b50"),
    (("magic", "beautiful", "shine", "sparkl", "glow"), "2728"),
    (("clap", "applause", "well"), "1f44f"),
)
_WORD = re.compile(r"[a-z][a-z'-]*")


def _stem_match(word: str, stem: str) -> bool:
    # short stems must be the whole word ("up", "no", "how"); longer ones may start a word
    return word == stem if len(stem) <= 3 else word.startswith(stem)


def emoji_for(text: str) -> str | None:
    """The emoji (codepoint) for a caption, or None when no word clearly matches."""
    words = _WORD.findall(text.lower())
    for stems, code in EMOJI_WORDS:
        if any(_stem_match(w, s) for w in words for s in stems):
            return code
    return None


def emoji_path(code: str) -> Path:
    return EMOJI_DIR / f"emoji_u{code}.png"


@dataclass(frozen=True)
class Styled:
    """A caption to draw: from ``start_s`` for ``duration_s`` (video time), with an optional emoji."""

    start_s: float
    duration_s: float
    text: str
    emoji: str | None = None


def with_emojis(captions: Sequence[Styled], gap_s: float = EMOJI_GAP_S) -> list[Styled]:
    """Give the key moments their emoji: a clear word match, at most one every ``gap_s`` seconds."""
    out: list[Styled] = []
    last = -gap_s
    for c in sorted(captions, key=lambda x: x.start_s):
        code = emoji_for(c.text) if c.start_s >= EMOJI_FIRST_S else None
        if code is not None and c.start_s - last >= gap_s and emoji_path(code).exists():
            out.append(replace(c, emoji=code))
            last = c.start_s
        else:
            out.append(replace(c, emoji=None))
    return out


def word_times(text: str, start_s: float, duration_s: float) -> list[tuple[float, float]]:
    """When each word of the caption is lit: the caption's time shared by word length."""
    words = text.split()
    if not words:
        return []
    weights = [len(w) + 1 for w in words]
    total = sum(weights)
    out, t = [], start_s
    for w in weights:
        d = duration_s * w / total
        out.append((t, t + d))
        t += d
    return out


def highlight_colour(accent: str) -> tuple[int, int, int]:
    """The brand accent when it is bright enough to read on a picture, otherwise gold."""
    r, g, b = (int(accent[i : i + 2], 16) for i in (1, 3, 5))
    luminance = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    return (r, g, b) if luminance >= 0.45 else GOLD


def draw_state(
    text: str,
    size: tuple[int, int],
    out: Path,
    *,
    lit: int | None = None,
    colour: tuple[int, int, int] = GOLD,
    emoji: str | None = None,
    emoji_scale: float = 1.0,
) -> Path:
    """One caption state as a transparent PNG: word ``lit`` (counting across both lines) in
    ``colour``, the others white, all with a soft shadow; the emoji above the text's right end."""
    w, h = size
    tall = h > w
    lines = [ln.split() for ln in text.strip().split("\n") if ln.strip()][:2]
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    if lines:
        size_px = int((w * 0.06) if tall else (h * 0.055))
        max_w = int(w * (0.86 if tall else 0.8))
        joined = [" ".join(ln) for ln in lines]
        f = min((fit(ln, "bold", max_w, size_px, size_px) for ln in joined), key=lambda x: x.size)
        probe = ImageDraw.Draw(img)
        space = probe.textlength(" ", font=f)
        line_h = int(f.size * 1.18)
        bottom = h - int(h * (0.2 if tall else 0.08))
        top = bottom - line_h * len(lines)
        stroke = max(1, f.size // 16)
        shadow = Image.new("RGBA", size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        texts = Image.new("RGBA", size, (0, 0, 0, 0))
        td = ImageDraw.Draw(texts)
        n = 0
        right_end = (w // 2, top)
        for row, words in enumerate(lines):
            widths = [probe.textlength(word, font=f) for word in words]
            x = (w - (sum(widths) + space * (len(words) - 1))) / 2
            y = top + row * line_h
            for word, ww in zip(words, widths, strict=True):
                off = max(2, f.size // 14)
                sd.text((x + off, y + off), word, font=f, fill=(0, 0, 0, 190))
                fill = colour if n == lit else WHITE
                td.text((x, y), word, font=f, fill=(*fill, 255), stroke_width=stroke,
                        stroke_fill=(0, 0, 0, 150))  # fmt: skip
                n += 1
                x += ww + space
            if row == 0:
                right_end = (int(x - space), y)
        shadow = shadow.filter(ImageFilter.GaussianBlur(max(2, f.size // 9)))
        img = Image.alpha_composite(Image.alpha_composite(img, shadow), texts)
        if emoji and emoji_scale > 0:
            side = max(8, int(f.size * 1.5 * emoji_scale))
            with Image.open(emoji_path(emoji)) as e:
                pic = e.convert("RGBA").resize((side, side), Image.Resampling.LANCZOS)
            base = int(f.size * 1.5)
            ex = min(w - base - 4, right_end[0] + int(f.size * 0.25)) + (base - side) // 2
            ey = max(4, right_end[1] - int(f.size * 1.15)) + (base - side) // 2
            img.alpha_composite(pic, (max(0, ex), max(0, ey)))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, format="PNG")
    return out


@dataclass(frozen=True)
class Frame:
    """One drawn state of the caption lane: ``png`` from ``start_s`` to ``end_s`` (video time)."""

    start_s: float
    end_s: float
    png: Path


def caption_frames(
    captions: Sequence[Styled], size: tuple[int, int], colour: tuple[int, int, int], folder: Path
) -> list[Frame]:
    """Every state of every caption, in time order: one per spoken word, the emoji popping in."""
    frames: list[Frame] = []

    def png(text: str, lit: int, emoji: str | None, scale: float) -> Path:
        key = hashlib.sha256(repr((text, lit, emoji, scale, size, colour)).encode()).hexdigest()[:20]
        path = folder / f"cc_{key}.png"
        if not path.exists():
            draw_state(text, size, path, lit=lit, colour=colour, emoji=emoji, emoji_scale=scale)
        return path

    for c in sorted(captions, key=lambda x: x.start_s):
        if not c.text.strip() or c.duration_s <= 0.05:
            continue
        for lit, (a, b) in enumerate(word_times(c.text.replace("\n", " "), c.start_s, c.duration_s)):
            if lit == 0 and c.emoji:
                t = a
                for d, scale in POP:
                    if t + d < b:
                        frames.append(Frame(t, t + d, png(c.text, lit, c.emoji, scale)))
                        t += d
                frames.append(Frame(t, b, png(c.text, lit, c.emoji, 1.0)))
            else:
                frames.append(Frame(a, b, png(c.text, lit, c.emoji, 1.0)))
    return frames
