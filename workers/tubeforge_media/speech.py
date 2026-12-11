"""Where a narration clip has speech: FFmpeg ``silencedetect`` (A20 captions, Phase 10 step C).

The narration file is read once; the silences FFmpeg reports are turned into speech spans. FFmpeg runs
from an argument list (the install path has spaces). Without FFmpeg the caller falls back to timing
by the clip's length, and the sync check says it was not measured.
"""

from __future__ import annotations

import re
from pathlib import Path

from tubeforge.content.captions import Span
from tubeforge_media.render.tools import Ffmpeg, Runner, run

NOISE_DB = -35  # quieter than this is a pause (TTS and cleaned-up recordings are well above it)
MIN_PAUSE_S = 0.25
MIN_SPEECH_S = 0.08

_START = re.compile(r"silence_start:\s*(-?[\d.]+)")
_END = re.compile(r"silence_end:\s*(-?[\d.]+)")


def parse_silences(log: str) -> list[Span]:
    """``silence_start`` / ``silence_end`` pairs from FFmpeg's log; an open silence runs to the end."""
    out: list[Span] = []
    start: float | None = None
    for line in log.splitlines():
        if m := _START.search(line):
            start = max(0.0, float(m.group(1)))
        elif (m := _END.search(line)) and start is not None:
            out.append(Span(start, float(m.group(1))))
            start = None
    if start is not None:
        out.append(Span(start, float("inf")))
    return out


def speech_from_silences(silences: list[Span], length_s: float) -> list[Span]:
    """The parts of ``[0, length_s]`` that are not silent."""
    spans: list[Span] = []
    at = 0.0
    for s in sorted(silences, key=lambda x: x.start_s):
        if s.start_s - at >= MIN_SPEECH_S:
            spans.append(Span(round(at, 3), round(min(s.start_s, length_s), 3)))
        at = max(at, min(s.end_s, length_s))
    if length_s - at >= MIN_SPEECH_S:
        spans.append(Span(round(at, 3), round(length_s, 3)))
    return [s for s in spans if s.length >= MIN_SPEECH_S]


def speech_spans(tools: Ffmpeg, path: Path, length_s: float, *, runner: Runner | None = None) -> list[Span]:
    """Speech spans of one audio file, in seconds from its start."""
    argv = [
        tools.ffmpeg, "-hide_banner", "-nostats", "-i", str(path),
        "-af", f"silencedetect=n={NOISE_DB}dB:d={MIN_PAUSE_S}", "-f", "null", "-",
    ]  # fmt: skip
    log = runner(argv) if runner else run(argv, timeout_s=600)
    return speech_from_silences(parse_silences(log), length_s)
