"""Caption rules and the sync check (A20, Phase 10 step C; VIDEO_PRODUCTION_SPEC §4 and §8).

A20 is deterministic: captions come from the narration text that was spoken (the storyboard's
verbatim narration), not from a model, so they never say something the video does not.

- :func:`chunk` splits a scene's narration into cue texts of at most 2 lines of 42 characters,
  breaking after a sentence, then a comma, then between words.
- :func:`align` places the cues on the speech of that narration clip: the speech spans (FFmpeg
  ``silencedetect`` on the clip, worker side) are laid end to end and each cue gets the share of
  speech time that its letters have, so a pause in the voice is a pause between cues.
- :func:`check_cues` checks a track (the owner's edits too): order, overlaps, the end of the video,
  empty cues (errors); long lines, more than 2 lines, very short or long cues, fast reading (warnings).
- :func:`sync_check` measures the track against the voice: the first cue of every narration clip
  must start within 200 ms of the speech onset, and no cue may sit in silence only.
- :func:`to_srt`, :func:`to_vtt` and :func:`parse` read and write the two formats YouTube accepts.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

LINE_MAX = 42  # characters per line (recommended)
LINES_MAX = 2
CUE_MIN_S = 0.7  # a cue shorter than this flashes by
CUE_MAX_S = 7.0
CPS_MAX = 20.0  # characters per second people can read
SYNC_TOLERANCE_S = 0.2  # VIDEO_PRODUCTION_SPEC §8: cue times vs narration ≤ 200 ms
RTL_LANGUAGES = frozenset({"ur", "ar", "fa", "he", "ps", "sd"})
REVIEW_LANGUAGES = frozenset({"ur"})  # the owner must read these before upload (spec page 18)
CUES_MAX = 5000
TEXT_MAX = 400

Level = Literal["ERROR", "WARN"]


@dataclass(frozen=True)
class Cue:
    start_s: float
    end_s: float
    text: str  # lines separated by "\n"


@dataclass(frozen=True)
class Span:
    start_s: float
    end_s: float

    @property
    def length(self) -> float:
        return max(0.0, self.end_s - self.start_s)


@dataclass(frozen=True)
class Segment:
    """One narration clip in the final video: where it plays, what it says and where the voice is."""

    scene: int  # position, 1-based
    start_s: float
    end_s: float
    text: str
    speech: tuple[Span, ...] = ()

    @property
    def onset_s(self) -> float:
        return self.speech[0].start_s if self.speech else self.start_s

    def as_json(self) -> dict[str, Any]:
        return {
            "scene": self.scene,
            "start_s": round(self.start_s, 3),
            "end_s": round(self.end_s, 3),
            "speech": [[round(s.start_s, 3), round(s.end_s, 3)] for s in self.speech],
        }

    @staticmethod
    def from_json(raw: dict[str, Any]) -> Segment:
        return Segment(
            scene=int(raw.get("scene") or 0),
            start_s=float(raw.get("start_s") or 0),
            end_s=float(raw.get("end_s") or 0),
            text="",
            speech=tuple(Span(float(a), float(b)) for a, b in raw.get("speech") or []),
        )


@dataclass(frozen=True)
class Issue:
    cue: int  # 1-based cue number; 0 = the whole track
    level: Level
    code: str
    message: str


@dataclass
class SyncResult:
    status: Literal["PASS", "FAIL", "NOT_MEASURED"]
    max_offset_ms: int = 0
    checked: int = 0
    failed: list[dict[str, Any]] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "tolerance_ms": round(SYNC_TOLERANCE_S * 1000),
            "max_offset_ms": self.max_offset_ms,
            "checked": self.checked,
            "failed": self.failed[:50],
        }


# ------------------------------------------------------------------------------- splitting text
def _clean(text: str) -> str:
    return " ".join(text.replace("<", "").replace(">", "").split())


def wrap(text: str, width: int = LINE_MAX) -> list[str]:
    """Greedy word wrap; a word longer than a line gets its own line."""
    lines: list[str] = []
    line = ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    if line:
        lines.append(line)
    return lines


def _balanced(text: str) -> str:
    """Two lines of similar length read better than a full line and a stub."""
    lines = wrap(text)
    if len(lines) != 2:
        return "\n".join(lines)
    words = text.split()
    best: tuple[int, str] | None = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        if len(a) <= LINE_MAX and len(b) <= LINE_MAX:
            score = abs(len(a) - len(b))
            if best is None or score < best[0]:
                best = (score, f"{a}\n{b}")
    return best[1] if best else "\n".join(lines)


_SENTENCE = re.compile(r"(?<=[.!?۔؟])\s+")
_CLAUSE = re.compile(r"(?<=[,;:،])\s+")


def fits(text: str) -> bool:
    """Fits one caption: at most 2 wrapped lines of 42 characters."""
    return len(wrap(text)) <= LINES_MAX and all(len(line) <= LINE_MAX for line in wrap(text))


def _pieces(text: str) -> list[str]:
    """Split at sentences, then clauses, then words, so every piece fits one caption."""
    out: list[str] = []
    for sentence in _SENTENCE.split(text):
        if fits(sentence):
            out.append(sentence)
            continue
        for clause in _CLAUSE.split(sentence):
            if fits(clause):
                out.append(clause)
                continue
            piece = ""
            for w in clause.split():
                if piece and not fits(f"{piece} {w}"):
                    out.append(piece)
                    piece = w
                else:
                    piece = f"{piece} {w}" if piece else w
            if piece:
                out.append(piece)
    return [p for p in out if p.strip()]


def chunk(text: str) -> list[str]:
    """Cue texts for one narration: whole sentences where they fit, joined while they still fit."""
    clean = _clean(text)
    if not clean:
        return []
    cues: list[str] = []
    for piece in _pieces(clean):
        joined = f"{cues[-1]} {piece}" if cues else piece
        if cues and not re.search(r"[.!?۔؟]$", cues[-1]) and fits(joined):
            cues[-1] = joined
        elif cues and len(cues[-1]) < 16 and fits(joined):
            cues[-1] = joined  # never leave a tiny cue on its own
        else:
            cues.append(piece)
    return [_balanced(c) for c in cues]


# ------------------------------------------------------------------------------- timing
def _speech_time(spans: Sequence[Span]) -> list[tuple[float, float, float]]:
    """(cumulative speech seconds at span start, span start, span end) for mapping speech time → clock."""
    out: list[tuple[float, float, float]] = []
    acc = 0.0
    for s in spans:
        if s.length > 0:
            out.append((acc, s.start_s, s.end_s))
            acc += s.length
    return out


def _clock(table: list[tuple[float, float, float]], t: float, *, ending: bool) -> float:
    """Clock time of speech time ``t``; at a span boundary an end stays in the earlier span."""
    for i, (acc, start, end) in enumerate(table):
        length = end - start
        last = i == len(table) - 1
        if t < acc + length or (ending and t <= acc + length) or last:
            return min(end, start + max(0.0, t - acc))
    return table[-1][2] if table else 0.0


def align(seg: Segment, texts: Sequence[str] | None = None) -> list[Cue]:
    """Cues for one narration clip, timed by the share of speech their letters take."""
    parts = list(texts) if texts is not None else chunk(seg.text)
    if not parts:
        return []
    spans = [s for s in seg.speech if s.length > 0] or [Span(seg.start_s, seg.end_s)]
    table = _speech_time(spans)
    total = sum(s.length for s in spans)
    weights = [max(1, len(p.replace("\n", " "))) for p in parts]
    whole = float(sum(weights))
    cues: list[Cue] = []
    done = 0.0
    for p, w in zip(parts, weights, strict=True):
        a = _clock(table, total * done / whole, ending=False)
        done += w
        b = _clock(table, total * done / whole, ending=True)
        cues.append(Cue(round(a, 3), round(max(b, a + 0.04), 3), p))
    return _stretch(cues, until=seg.end_s)


def _stretch(cues: list[Cue], *, until: float) -> list[Cue]:
    """Give very short cues a little more time, into the silence after them, never over the next."""
    out: list[Cue] = []
    for i, c in enumerate(cues):
        limit = cues[i + 1].start_s if i + 1 < len(cues) else until
        end = c.end_s
        if end - c.start_s < CUE_MIN_S:
            end = min(limit, c.start_s + CUE_MIN_S)
        out.append(Cue(c.start_s, round(max(end, c.end_s), 3), c.text))
    return out


def build(segments: Iterable[Segment], *, duration_s: float) -> list[Cue]:
    """The whole track: every narration clip's cues, in order, inside the video."""
    cues: list[Cue] = []
    for seg in sorted(segments, key=lambda s: s.start_s):
        for c in align(seg):
            start = max(c.start_s, cues[-1].end_s if cues else 0.0)
            end = min(c.end_s, duration_s)
            if end - start >= 0.04:
                cues.append(Cue(round(start, 3), round(end, 3), c.text))
    return cues


# ------------------------------------------------------------------------------- checks
def check_cues(cues: Sequence[Cue], *, duration_s: float) -> list[Issue]:
    issues: list[Issue] = []
    if not cues:
        return [Issue(0, "ERROR", "NO_CUES", "The track has no captions.")]
    if len(cues) > CUES_MAX:
        issues.append(Issue(0, "ERROR", "TOO_MANY", f"At most {CUES_MAX} captions."))
    prev_end = 0.0
    for n, c in enumerate(cues, start=1):
        text = c.text.strip()
        if not text:
            issues.append(Issue(n, "ERROR", "EMPTY", "This caption has no text."))
        if len(text) > TEXT_MAX:
            issues.append(Issue(n, "ERROR", "TOO_LONG", f"At most {TEXT_MAX} characters per caption."))
        if "<" in text or ">" in text:
            issues.append(Issue(n, "ERROR", "ANGLE_BRACKETS", "Captions cannot contain < or >."))
        if c.end_s <= c.start_s:
            issues.append(Issue(n, "ERROR", "TIMES", "The end must come after the start."))
        if c.start_s < prev_end - 0.0005:
            issues.append(Issue(n, "ERROR", "OVERLAP", "This caption starts before the one above ends."))
        if duration_s > 0 and c.end_s > duration_s + 0.05:
            issues.append(Issue(n, "ERROR", "AFTER_END", "This caption runs past the end of the video."))
        prev_end = max(prev_end, c.end_s)
        lines = text.split("\n")
        if len(lines) > LINES_MAX:
            issues.append(Issue(n, "WARN", "LINES", f"More than {LINES_MAX} lines is hard to read."))
        if any(len(line) > LINE_MAX for line in lines):
            issues.append(Issue(n, "WARN", "LINE_LONG", f"A line is longer than {LINE_MAX} characters."))
        length = c.end_s - c.start_s
        if 0 < length < CUE_MIN_S:
            issues.append(Issue(n, "WARN", "SHORT", "On screen for less than 0.7 seconds."))
        if length > CUE_MAX_S:
            issues.append(Issue(n, "WARN", "LONG", "On screen for more than 7 seconds."))
        if length > 0 and len(text.replace("\n", " ")) / length > CPS_MAX:
            issues.append(Issue(n, "WARN", "FAST", "Too many words for the time it is shown."))
    return issues


def has_errors(issues: Iterable[Issue]) -> bool:
    return any(i.level == "ERROR" for i in issues)


def issues_json(issues: Iterable[Issue]) -> list[dict[str, Any]]:
    return [{"cue": i.cue, "level": i.level, "code": i.code, "message": i.message} for i in issues]


def _overlap(c: Cue, spans: Iterable[Span]) -> float:
    return sum(max(0.0, min(c.end_s, s.end_s) - max(c.start_s, s.start_s)) for s in spans)


def sync_check(cues: Sequence[Cue], segments: Sequence[Segment]) -> SyncResult:
    """Each narration clip's first caption must start within 200 ms of the voice; none in silence only."""
    measured = [s for s in segments if s.speech]
    if not cues or not measured:
        return SyncResult("NOT_MEASURED")
    result = SyncResult("PASS")
    speech = [sp for s in measured for sp in s.speech]
    for seg in measured:
        inside = [(n, c) for n, c in enumerate(cues, start=1) if seg.start_s - 1.0 <= c.start_s < seg.end_s]
        if not inside:
            result.failed.append({"cue": 0, "scene": seg.scene, "code": "MISSING", "offset_ms": None,
                                  "message": f"Scene {seg.scene} is spoken but has no caption."})  # fmt: skip
            continue
        n, first = min(inside, key=lambda nc: abs(nc[1].start_s - seg.onset_s))
        offset = first.start_s - seg.onset_s
        ms = round(offset * 1000)
        result.checked += 1
        result.max_offset_ms = max(result.max_offset_ms, abs(ms))
        if abs(offset) > SYNC_TOLERANCE_S + 1e-6:
            early = "before" if offset < 0 else "after"
            why = f"Starts {abs(ms)} ms {early} the voice in scene {seg.scene}."
            result.failed.append(
                {"cue": n, "scene": seg.scene, "code": "OFFSET", "offset_ms": ms, "message": why}
            )
    for n, c in enumerate(cues, start=1):
        if _overlap(c, speech) <= 0:
            result.failed.append({"cue": n, "scene": None, "code": "SILENCE", "offset_ms": None,
                                  "message": "Shown while nobody speaks."})  # fmt: skip
    if result.failed:
        result.status = "FAIL"
    return result


# ------------------------------------------------------------------------------- formats
def _ts(seconds: float, sep: str) -> str:
    ms = max(0, round(seconds * 1000))
    h, rest = divmod(ms, 3_600_000)
    m, rest = divmod(rest, 60_000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def to_srt(cues: Sequence[Cue]) -> str:
    blocks = [f"{n}\n{_ts(c.start_s, ',')} --> {_ts(c.end_s, ',')}\n{c.text}" for n, c in enumerate(cues, 1)]
    return "\n\n".join(blocks) + "\n"


def to_vtt(cues: Sequence[Cue]) -> str:
    blocks = [f"{_ts(c.start_s, '.')} --> {_ts(c.end_s, '.')}\n{c.text}" for c in cues]
    return "WEBVTT\n\n" + "\n\n".join(blocks) + "\n"


_TIME = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")
_ARROW = re.compile(rf"^\s*({_TIME.pattern})\s*-->\s*({_TIME.pattern})")


def _seconds(m: re.Match[str], at: int) -> float:
    h, mi, s, ms = (m.group(at + i) for i in range(4))
    return int(h or 0) * 3600 + int(mi) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse(text: str) -> list[Cue]:
    """SRT or WebVTT → cues. Raises ValueError naming the first line it cannot read."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿").split("\n")
    cues: list[Cue] = []
    i = 0
    if lines and lines[0].startswith("WEBVTT"):
        i = 1
    while i < len(lines):
        line = lines[i]
        m = _ARROW.match(line)
        if not m:
            stray = line.strip() and not line.strip().isdigit() and not line.startswith(("NOTE", "STYLE"))
            if stray and (i + 1 >= len(lines) or not _ARROW.match(lines[i + 1])):
                raise ValueError(f"Line {i + 1} is not a caption time: {line.strip()[:60]}")
            i += 1
            continue
        start, end = _seconds(m, 2), _seconds(m, 7)
        body: list[str] = []
        i += 1
        while i < len(lines) and lines[i].strip():
            body.append(lines[i].strip())
            i += 1
        cues.append(Cue(round(start, 3), round(end, 3), "\n".join(body)))
    return cues
