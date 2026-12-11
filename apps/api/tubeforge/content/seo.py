"""SEO package rules (THUMBNAIL_SEO_SPEC §2) — one place for the worker (A19's answer) and the API (owner
edits), so both check the same way.

YouTube's own limits are errors (the upload would be refused): title ≤ 100 characters, description
≤ 5000 **bytes**, no ``<`` or ``>``, tags ≤ 500 characters counted YouTube's way. TubeForge's honesty
rules are errors too: no bait phrases or fake badges, no money or view promises, no number the video
does not say. Style advice (title ≤ 70 characters, ≤ 3 hashtags, 5–15 tags, ALL-CAPS words) is a
warning. Chapters follow YouTube's rule and are checked against the final video's length.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from typing import Any, Literal

from tubeforge.research import forbidden

TITLE_MAX = 100
TITLE_GOOD = 70
DESCRIPTION_MAX_BYTES = 5000
TAGS_MAX_CHARS = 500
TAG_MAX = 100
HASHTAGS_MAX = 15
HASHTAGS_GOOD = 3
TAGS_GOOD = (5, 15)
CHAPTERS_MIN = 3
CHAPTER_MIN_S = 10
CHAPTER_TITLE_MAX = 100

Level = Literal["ERROR", "WARN"]

DECEPTIVE: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\(?\s*not\s+clickbait\s*\)?"), "“not clickbait”"),
    (re.compile(r"\bLIVE\b"), "a fake “LIVE” label"),
    (re.compile(r"(?i)\bbreaking(?:\s+news)?\b"), "“breaking”"),
    (re.compile(r"(?i)100\s*%\s*guaranteed"), "“100% guaranteed”"),
    (re.compile(r"(?i)you\s+won'?t\s+believe"), "“you won't believe”"),
    (re.compile(r"(?i)\bgiveaway\b|\bfree\s+iphone\b|\bsubscribe\s+to\s+win\b"), "a giveaway"),
    (re.compile(r"(?i)\bclick\s+here\b|\bgone\s+wrong\b|\bshocking\b"), "a bait phrase"),
)
_NUMBER = re.compile(r"\d[\d,.]*%?")
_URL = re.compile(r"https?://[^\s<>()]+")
_ANGLE = re.compile(r"[<>]")
_CAPS_WORD = re.compile(r"\b[^\W\d_]{5,}\b")


@dataclass(frozen=True)
class Issue:
    field: str  # title | title_options | description | tags | hashtags | chapters
    level: Level
    code: str
    message: str


@dataclass(frozen=True)
class Chapter:
    start_s: int
    title: str


# --------------------------------------------------------------------------------------- helpers
def numbers(text: str) -> set[str]:
    """Numbers as written, normalised: "9,000" → "9000", "12.5%" → "12.5%"."""
    return {n for m in _NUMBER.findall(text) if (n := m.rstrip(".,").replace(",", ""))}


def deceptive(text: str) -> list[str]:
    return [label for rx, label in DECEPTIVE if rx.search(text)] + [
        f"“{h.phrase}”" for h in forbidden.scan(text)
    ]


def caps_words(text: str) -> list[str]:
    """Shouted words: 5+ letters all in capitals (short ones such as AI, NASA or USA are acronyms)."""
    return [w for w in _CAPS_WORD.findall(text) if w.isupper()]


def tags_length(tags: list[str]) -> int:
    """YouTube's count: the commas between tags count, and a tag with a space counts its two quotes."""
    if not tags:
        return 0
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + len(tags) - 1


def clean_tag(tag: str) -> str:
    return " ".join(re.sub(r"[<>,#]", " ", tag).split())[:TAG_MAX]


def clean_hashtag(tag: str) -> str:
    """'#Calm science' → '#CalmScience' (a hashtag has no spaces)."""
    words = re.sub(r"[^\w]", " ", tag).split()
    body = "".join(w[:1].upper() + w[1:] for w in words) if len(words) > 1 else "".join(words)
    return f"#{body[:50]}" if body else ""


def stamp(seconds: int) -> str:
    h, rest = divmod(max(0, int(seconds)), 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def chapters_text(chapters: list[Chapter]) -> str:
    return "\n".join(f"{stamp(c.start_s)} {c.title}" for c in chapters)


def urls(text: str) -> list[str]:
    return [u.rstrip(".,;:!?") for u in _URL.findall(text)]


def byte_len(text: str) -> int:
    return len(text.encode("utf-8"))


def cut_bytes(text: str, limit: int) -> str:
    """At most ``limit`` UTF-8 bytes, cut at a whole character (Urdu letters are 2 bytes each)."""
    data = text.encode("utf-8")
    if len(data) <= limit:
        return text
    return data[:limit].decode("utf-8", errors="ignore").rstrip()


# ------------------------------------------------------------------------------------ the checks
def check_title(title: str, *, allowed_numbers: set[str], field: str = "title") -> list[Issue]:
    out: list[Issue] = []
    if not title.strip():
        return [Issue(field, "ERROR", "EMPTY", "The title is empty.")]
    if len(title) > TITLE_MAX:
        out.append(Issue(field, "ERROR", "TOO_LONG", f"{len(title)} characters; YouTube allows {TITLE_MAX}."))
    elif len(title) > TITLE_GOOD:
        out.append(
            Issue(
                field, "WARN", "LONG", f"{len(title)} characters; titles over {TITLE_GOOD} are cut on phones."
            )
        )
    if _ANGLE.search(title):
        out.append(Issue(field, "ERROR", "ANGLE_BRACKETS", "YouTube does not allow < or > in a title."))
    for label in deceptive(title):
        out.append(Issue(field, "ERROR", "MISLEADING", f"Misleading words: {label}."))
    extra = sorted(numbers(title) - allowed_numbers)
    if extra:
        out.append(
            Issue(field, "ERROR", "NUMBER_NOT_IN_VIDEO",
                  f"The video does not say {', '.join(extra)}: use only numbers from the script or research.")
        )  # fmt: skip
    shouted = caps_words(title)
    if shouted:
        out.append(
            Issue(field, "WARN", "ALL_CAPS", f"Words in capitals read as shouting: {', '.join(shouted)}.")
        )
    return out


def check_description(text: str) -> list[Issue]:
    out: list[Issue] = []
    size = byte_len(text)
    if size > DESCRIPTION_MAX_BYTES:
        out.append(
            Issue("description", "ERROR", "TOO_LONG",
                  f"{size} bytes; YouTube allows {DESCRIPTION_MAX_BYTES} (letters outside A–Z count 2–3).")
        )  # fmt: skip
    if _ANGLE.search(text):
        out.append(Issue("description", "ERROR", "ANGLE_BRACKETS", "YouTube does not allow < or > here."))
    for label in deceptive(text):
        out.append(Issue("description", "ERROR", "MISLEADING", f"Misleading words: {label}."))
    return out


def check_tags(tags: list[str]) -> list[Issue]:
    out: list[Issue] = []
    total = tags_length(tags)
    if total > TAGS_MAX_CHARS:
        out.append(
            Issue("tags", "ERROR", "TOO_LONG", f"{total} characters; YouTube allows {TAGS_MAX_CHARS}.")
        )
    bad = [t for t in tags if _ANGLE.search(t) or "," in t]
    if bad:
        out.append(Issue("tags", "ERROR", "BAD_CHARACTERS", "Tags cannot contain <, > or commas."))
    if any(deceptive(t) for t in tags):
        out.append(Issue("tags", "ERROR", "MISLEADING", "A tag has misleading words."))
    lo, hi = TAGS_GOOD
    if tags and not lo <= len(tags) <= hi:
        out.append(Issue("tags", "WARN", "COUNT", f"{len(tags)} tags; {lo}–{hi} relevant tags work best."))
    return out


def check_hashtags(hashtags: list[str]) -> list[Issue]:
    out: list[Issue] = []
    if len(hashtags) > HASHTAGS_MAX:
        out.append(
            Issue(
                "hashtags",
                "ERROR",
                "TOO_MANY",
                f"{len(hashtags)} hashtags; YouTube ignores all over {HASHTAGS_MAX}.",
            )
        )
    elif len(hashtags) > HASHTAGS_GOOD:
        out.append(
            Issue(
                "hashtags", "WARN", "MANY", f"YouTube shows only the first {HASHTAGS_GOOD} above the title."
            )
        )
    if any(not re.fullmatch(r"#\w{1,50}", h) for h in hashtags):
        out.append(Issue("hashtags", "ERROR", "FORMAT", "A hashtag starts with # and has no spaces."))
    return out


def check_chapters(chapters: list[Chapter], *, duration_s: float, fmt: str) -> list[Issue]:
    """YouTube's chapter rule, against the final video: first at 0:00, at least 3, each at least 10 s."""
    if not chapters:
        return []
    if fmt != "LONG":
        return [Issue("chapters", "ERROR", "SHORTS", "Shorts have no chapters.")]
    out: list[Issue] = []
    if chapters[0].start_s != 0:
        out.append(Issue("chapters", "ERROR", "NO_ZERO", "The first chapter must start at 0:00."))
    if len(chapters) < CHAPTERS_MIN:
        out.append(Issue("chapters", "ERROR", "TOO_FEW", f"YouTube needs at least {CHAPTERS_MIN} chapters."))
    starts = [c.start_s for c in chapters]
    if starts != sorted(set(starts)):
        out.append(
            Issue("chapters", "ERROR", "ORDER", "Chapters must go forward in time, each at its own time.")
        )
    ends = [*starts[1:], duration_s]
    if any(c.start_s >= duration_s for c in chapters):
        out.append(
            Issue(
                "chapters",
                "ERROR",
                "AFTER_END",
                f"A chapter starts after the video ends ({stamp(int(duration_s))}).",
            )
        )
    elif any(end - start < CHAPTER_MIN_S for start, end in zip(starts, ends, strict=True)):
        out.append(
            Issue(
                "chapters",
                "ERROR",
                "TOO_SHORT",
                f"Each chapter must be at least {CHAPTER_MIN_S} seconds long.",
            )
        )
    for c in chapters:
        if not c.title.strip() or len(c.title) > CHAPTER_TITLE_MAX or _ANGLE.search(c.title):
            out.append(
                Issue(
                    "chapters",
                    "ERROR",
                    "TITLE",
                    f"Chapter {stamp(c.start_s)} needs a title of 1–{CHAPTER_TITLE_MAX} characters, "
                    "without < or >.",
                )
            )
            break
    return out  # fmt: skip


def check_package(
    *,
    title: str | None,
    title_options: list[str],
    description: str,
    tags: list[str],
    hashtags: list[str],
    chapters: list[Chapter],
    duration_s: float,
    fmt: str,
    allowed_numbers: set[str],
) -> list[Issue]:
    out: list[Issue] = []
    if title is None or not title.strip():
        out.append(Issue("title", "WARN", "NOT_CHOSEN", "Choose a title before the upload."))
    else:
        out += check_title(title, allowed_numbers=allowed_numbers)
    for i, option in enumerate(title_options, start=1):
        if option != title:
            out += [
                Issue(f"title_options.{i}", x.level, x.code, x.message)
                for x in check_title(option, allowed_numbers=allowed_numbers)
                if x.level == "ERROR"
            ]
    out += check_description(description)
    out += check_tags(tags)
    out += check_hashtags(hashtags)
    out += check_chapters(chapters, duration_s=duration_s, fmt=fmt)
    return out


def has_errors(issues: list[Issue]) -> bool:
    return any(i.level == "ERROR" for i in issues)


def as_json(issues: list[Issue]) -> list[dict[str, Any]]:
    return [asdict(i) for i in issues]


def package_sha(fields: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
