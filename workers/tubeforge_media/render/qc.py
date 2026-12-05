"""Measurements for the quality check (VIDEO_PRODUCTION_SPEC §8): what is in a rendered file.

One ffprobe call (streams, size, frame rate, start times, durations) and one FFmpeg pass with
``blackdetect``, ``freezedetect``, ``silencedetect`` and ``ebur128`` (true peak). No judgement here:
the rules and thresholds are the auditor's (A23).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any

from tubeforge_media.render.tools import Ffmpeg, RenderError, Runner, probe

#: The detector settings of VIDEO_PRODUCTION_SPEC §8.
BLACK = "blackdetect=d=2:pix_th=0.10"
FREEZE = "freezedetect=n=-60dB:d=3"
SILENCE = "silencedetect=n=-50dB:d=3"
LOUDNESS = "ebur128=peak=true:framelog=verbose"

Span = tuple[float, float]

_NUM = r"(-?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?|-?inf|nan)"
_BLACK = re.compile(rf"black_start:\s*{_NUM}\s+black_end:\s*{_NUM}")
_FREEZE_START = re.compile(rf"freeze_start:\s*{_NUM}")
_FREEZE_END = re.compile(rf"freeze_end:\s*{_NUM}")
_SIL_START = re.compile(rf"silence_start:\s*{_NUM}")
_SIL_END = re.compile(rf"silence_end:\s*{_NUM}")
_I = re.compile(rf"\bI:\s+{_NUM}\s+LUFS")
_PEAK = re.compile(rf"\bPeak:\s+{_NUM}\s+dBFS")


@dataclass
class Measures:
    readable: bool
    duration_s: float = 0.0
    video_streams: int = 0
    audio_streams: int = 0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    video_codec: str = ""
    audio_codec: str = ""
    av_start_offset_ms: float = 0.0
    av_end_offset_ms: float = 0.0
    integrated_lufs: float | None = None
    true_peak_dbtp: float | None = None
    black: list[Span] = field(default_factory=list)
    frozen: list[Span] = field(default_factory=list)
    silent: list[Span] = field(default_factory=list)
    error: str = ""

    def dump(self) -> dict[str, Any]:
        return asdict(self)


def _f(text: str) -> float:
    return float(text)


def _rate(text: str | None) -> float:
    try:
        return float(Fraction(text or "0"))
    except (ValueError, ZeroDivisionError):
        return 0.0


def _pairs(log: str, start: re.Pattern[str], end: re.Pattern[str], until: float) -> list[Span]:
    """Start/end events in log order; a run still open at the end of the file ends there."""
    events = sorted(
        [(m.start(), "s", _f(m.group(1))) for m in start.finditer(log)]
        + [(m.start(), "e", _f(m.group(1))) for m in end.finditer(log)]
    )
    out: list[Span] = []
    opened: float | None = None
    for _, kind, t in events:
        if kind == "s":
            opened = t if opened is None else opened
        elif opened is not None:
            out.append((max(0.0, opened), t))
            opened = None
    if opened is not None and until > opened:
        out.append((max(0.0, opened), until))
    return out


def parse_detectors(log: str, duration_s: float) -> dict[str, Any]:
    """Black, frozen and silent runs, integrated loudness and true peak from the FFmpeg log."""
    black = [(max(0.0, _f(a)), _f(b)) for a, b in _BLACK.findall(log)]
    integrated = [_f(v) for v in _I.findall(log)]
    peaks = [_f(v) for v in _PEAK.findall(log)]
    return {
        "black": black,
        "frozen": _pairs(log, _FREEZE_START, _FREEZE_END, duration_s),
        "silent": _pairs(log, _SIL_START, _SIL_END, duration_s),
        "integrated_lufs": integrated[-1] if integrated else None,
        "true_peak_dbtp": peaks[-1] if peaks else None,
    }


def _stream_end(s: dict[str, Any]) -> float:
    return float(s.get("start_time", 0) or 0) + float(s.get("duration", 0) or 0)


def measure(tools: Ffmpeg, path: Path, *, run: Runner) -> Measures:
    """Everything the quality check needs from one file. An unreadable file → ``readable=False``."""
    try:
        info = probe(tools, path)
    except RenderError as exc:
        return Measures(readable=False, error=str(exc))
    streams = info.get("streams", []) if path.exists() else []
    video = [s for s in streams if s.get("codec_type") == "video"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    duration = float(info.get("format", {}).get("duration", 0) or 0)
    if not video or duration <= 0:
        return Measures(readable=False, audio_streams=len(audio), error="The file has no readable picture.")
    v = video[0]
    m = Measures(
        readable=True,
        duration_s=round(duration, 3),
        video_streams=len(video),
        audio_streams=len(audio),
        width=int(v.get("width", 0) or 0),
        height=int(v.get("height", 0) or 0),
        fps=round(_rate(v.get("avg_frame_rate")) or _rate(v.get("r_frame_rate")), 3),
        video_codec=str(v.get("codec_name", "")),
        audio_codec=str(audio[0].get("codec_name", "")) if audio else "",
    )
    if audio:
        a = audio[0]
        start = float(a.get("start_time", 0) or 0) - float(v.get("start_time", 0) or 0)
        m.av_start_offset_ms = round(abs(start) * 1000, 1)
        if a.get("duration") and v.get("duration"):
            m.av_end_offset_ms = round(abs(_stream_end(a) - _stream_end(v)) * 1000, 1)
        graph = f"[0:v:0]{BLACK},{FREEZE}[v];[0:a:0]{SILENCE},{LOUDNESS}[a]"
        maps = ["-map", "[v]", "-map", "[a]"]
    else:
        graph = f"[0:v:0]{BLACK},{FREEZE}[v]"
        maps = ["-map", "[v]"]
    try:
        log = run(
            [
                tools.ffmpeg, "-hide_banner", "-nostdin", "-nostats", "-loglevel", "info",
                "-i", str(path), "-filter_complex", graph, *maps, "-f", "null", "-",
            ]
        )  # fmt: skip
    except RenderError as exc:
        m.readable, m.error = False, f"The file could not be decoded to the end: {exc}"
        return m
    found = parse_detectors(log, duration)
    m.black, m.frozen, m.silent = found["black"], found["frozen"], found["silent"]
    for key in ("integrated_lufs", "true_peak_dbtp"):
        value = found[key]
        setattr(m, key, None if value is None or not math.isfinite(value) else round(value, 2))
    return m


# ---------------------------------------------------------------------------------- span helpers
def merge(spans: Iterable[Span]) -> list[Span]:
    out: list[Span] = []
    for a, b in sorted((a, b) for a, b in spans if b > a):
        if out and a <= out[-1][1] + 1e-6:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def subtract(spans: Iterable[Span], allowed: Sequence[Span]) -> list[Span]:
    """The parts of ``spans`` outside ``allowed`` (e.g. a frozen run minus the intended stills)."""
    allowed = merge(allowed)
    out: list[Span] = []
    for a, b in merge(spans):
        cur = a
        for x, y in allowed:
            if y <= cur or x >= b:
                continue
            if x > cur:
                out.append((cur, x))
            cur = max(cur, y)
            if cur >= b:
                break
        if cur < b:
            out.append((cur, b))
    return out


def complement(spans: Iterable[Span], total: float) -> list[Span]:
    out: list[Span] = []
    cur = 0.0
    for a, b in merge(spans):
        if a > cur:
            out.append((cur, a))
        cur = max(cur, b)
    if cur < total:
        out.append((cur, total))
    return out


def longest(spans: Iterable[Span]) -> float:
    return round(max((b - a for a, b in spans), default=0.0), 3)
