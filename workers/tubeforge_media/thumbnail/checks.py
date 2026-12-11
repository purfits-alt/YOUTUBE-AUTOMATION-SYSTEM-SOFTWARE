"""Thumbnail checks (THUMBNAIL_SEO_SPEC §1.3). Each check is PASS, WARN (can still be chosen), FAIL
(cannot be chosen) or INFO (not measurable, e.g. text on the owner's own picture).

| Code | Rule |
|---|---|
| DIMENSIONS | aspect within ±1 %, short side ≥ 640 px |
| FILE | ≤ 50 MB, JPEG or PNG |
| CONTRAST | text vs what is behind it ≥ 4.5 : 1 |
| SMALL_SIZE | cap height ≥ 9 px at 168 × 94 (phone list size); also shown at 320 × 180 |
| WORDS | ≤ 5 words (warning above 6) |
| FAKE_UI | no fake "LIVE" badges, play buttons, bells, "not clickbait", giveaways (FAIL) |
| NUMBERS | every number in the text is said in the script or in the research (FAIL otherwise) |
| SAFE_AREA | Shorts: the text inside the middle 70 % (warning) |
| TEXT_DRAWN | the font could draw the letters (warning: add the text in another app) |
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Any, Literal

from PIL import Image

from tubeforge_media.thumbnail.compose import Aspect, TextMeta

Status = Literal["PASS", "WARN", "FAIL", "INFO"]
MAX_BYTES = 50 * 1024 * 1024
MIN_SIDE = 640
MIN_CAP_AT_PHONE = 9.0
PHONE = (168, 94)
LIST = (320, 180)
MAX_WORDS = 5
WARN_WORDS = 6
#: Fake interface elements and deceptive phrases (§1.3 "Misleading presentation", §2.2 blacklist).
FAKE_UI = (
    (re.compile(r"\bLIVE\b"), "a fake “LIVE” badge"),
    (re.compile(r"(?i)\bbreaking news\b"), "“breaking news”"),
    (re.compile(r"(?i)not\s+clickbait"), "“not clickbait”"),
    (re.compile(r"(?i)100\s*%\s*guaranteed"), "“100% guaranteed”"),
    (re.compile(r"(?i)you\s+won'?t\s+believe"), "“you won't believe”"),
    (re.compile(r"(?i)\bgiveaway\b|\bfree\s+iphone\b|\bsubscribe\s+to\s+win\b"), "a giveaway"),
    (re.compile(r"(?i)\bclick\s+here\b"), "“click here”"),
    (re.compile("[▶►⏯\U0001f514\U0001f534]"), "a play button, bell or red dot"),
)
_NUMBER = re.compile(r"\d[\d,.]*%?")


@dataclass(frozen=True)
class Check:
    code: str
    status: Status
    detail: str
    value: float | None = None


def numbers(text: str) -> set[str]:
    """Numbers as written, normalised: "9,000" → "9000", "12.5%" → "12.5%"."""
    out = set()
    for m in _NUMBER.findall(text):
        n = m.rstrip(".,").replace(",", "")
        if n:
            out.add(n)
    return out


def word_count(text: str) -> int:
    return len([w for w in re.split(r"\s+", text.strip()) if re.search(r"\w", w)])


def fake_ui(text: str) -> list[str]:
    return [label for pattern, label in FAKE_UI if pattern.search(text)]


def _size_check(data: bytes) -> tuple[Check, Image.Image | None, str | None]:
    try:
        img = Image.open(io.BytesIO(data))
        fmt = img.format
        img.load()
    except Exception:
        return Check("FILE", "FAIL", "Not a picture TubeForge can read."), None, None
    if fmt not in ("JPEG", "PNG"):
        return Check("FILE", "FAIL", f"{fmt or 'This'} file: YouTube takes JPEG or PNG."), img, fmt
    mb = len(data) / 1024 / 1024
    if len(data) > MAX_BYTES:
        return Check("FILE", "FAIL", f"{mb:.1f} MB: YouTube takes up to 50 MB.", round(mb, 2)), img, fmt
    return Check("FILE", "PASS", f"{fmt}, {mb:.1f} MB (up to 50 MB).", round(mb, 2)), img, fmt


def _dimensions(img: Image.Image, aspect: Aspect) -> Check:
    w, h = img.size
    want = 16 / 9 if aspect == "16:9" else 9 / 16
    off = abs(w / h - want) / want
    short = min(w, h)
    if off > 0.01:
        return Check("DIMENSIONS", "FAIL", f"{w} × {h} is not {aspect}.", round(off * 100, 2))
    if short < MIN_SIDE:
        return Check("DIMENSIONS", "FAIL", f"{w} × {h}: at least {MIN_SIDE} px on the short side.", short)
    best = "3840 × 2160" if aspect == "16:9" else "2160 × 3840"
    if max(w, h) < 3840:
        return Check("DIMENSIONS", "PASS", f"{w} × {h} ({aspect}; {best} is best).", short)
    return Check("DIMENSIONS", "PASS", f"{w} × {h} ({aspect}).", short)


def run_checks(
    data: bytes,
    *,
    aspect: Aspect,
    overlay_text: str,
    text: TextMeta | None,
    allowed_numbers: Iterable[str] | None,
) -> list[Check]:
    """All checks for one thumbnail file. ``text`` is None for the owner's own picture (not measured)."""
    file_check, img, _ = _size_check(data)
    out = [file_check]
    if img is None:
        return out
    out.insert(0, _dimensions(img, aspect))
    words = word_count(overlay_text)
    if overlay_text.strip():
        if words > WARN_WORDS:
            out.append(Check("WORDS", "WARN", f"{words} words: 5 or fewer read best on a phone.", words))
        else:
            out.append(Check("WORDS", "PASS", f"{words} word{'s' if words != 1 else ''}.", words))
        found = fake_ui(overlay_text)
        if found:
            out.append(Check("FAKE_UI", "FAIL", "Misleading: " + ", ".join(found) + ".", len(found)))
        else:
            out.append(Check("FAKE_UI", "PASS", "No fake badges, buttons or bait phrases."))
        if allowed_numbers is not None:
            allowed = set(allowed_numbers)
            missing = sorted(n for n in numbers(overlay_text) if n not in allowed)
            if missing:
                out.append(
                    Check("NUMBERS", "FAIL", "Not in the script or research: " + ", ".join(missing) + ".")
                )
            elif numbers(overlay_text):
                out.append(Check("NUMBERS", "PASS", "Every number is in the script or research."))
    if text is None:
        if overlay_text.strip() or not out:
            out.append(Check("CONTRAST", "INFO", "Your own picture: check the small previews yourself."))
        return out
    if not text.drawn:
        out.append(
            Check(
                "TEXT_DRAWN", "WARN",
                "The installed font cannot draw these letters; add the text in another app or upload "
                "your own thumbnail.",
            )
        )  # fmt: skip
        return out
    if text.contrast >= 4.5:
        out.append(Check("CONTRAST", "PASS", f"{text.contrast:.1f} : 1 (at least 4.5 : 1).", text.contrast))
    else:
        out.append(Check("CONTRAST", "FAIL", f"{text.contrast:.1f} : 1: needs 4.5 : 1.", text.contrast))
    w = img.size[0]
    phone = text.cap_px * PHONE[0] / w if aspect == "16:9" else text.cap_px * PHONE[1] / w
    listed = text.cap_px * LIST[0] / w if aspect == "16:9" else text.cap_px * LIST[1] / w
    if phone >= MIN_CAP_AT_PHONE:
        out.append(
            Check(
                "SMALL_SIZE", "PASS",
                f"Letters {phone:.0f} px tall on a phone list, {listed:.0f} px at 320 wide.", round(phone, 1),
            )
        )  # fmt: skip
    else:
        out.append(
            Check(
                "SMALL_SIZE", "WARN",
                f"Letters only {phone:.1f} px tall on a phone list (9 px or more reads well): "
                "use fewer words.",
                round(phone, 1),
            )
        )  # fmt: skip
    if aspect == "9:16":
        h = img.size[1]
        top, bottom = text.box[1] / h, text.box[3] / h
        if top < 0.15 or bottom > 0.85:
            out.append(Check("SAFE_AREA", "WARN", "Keep the text inside the middle 70 % of a Short."))
        else:
            out.append(Check("SAFE_AREA", "PASS", "The text is inside the middle 70 %."))
    return out


def passed(checks: Iterable[Check | dict[str, Any]]) -> bool:
    """Can be chosen: no check failed (warnings are allowed)."""
    return all((c.status if isinstance(c, Check) else c.get("status")) != "FAIL" for c in checks)


def as_json(checks: Iterable[Check]) -> list[dict[str, Any]]:
    return [asdict(c) for c in checks]
