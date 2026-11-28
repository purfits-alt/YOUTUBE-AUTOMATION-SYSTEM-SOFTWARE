"""WAV checks and clean-up for narration (Phase 8 step C). Standard library only.

- :func:`read_wav` accepts 16-bit PCM WAV, mono or stereo, 16–48 kHz, up to 10 minutes; anything else
  is refused with a plain reason (:class:`AudioError`).
- :func:`clean` makes every take alike for the video: mono, silence trimmed at both ends (a short
  pause kept), peaks at −1 dBFS (gain limited to +20 dB so a near-silent take is not blown up).

The browser recorder already asks for the microphone's noise suppression, echo cancellation and
automatic gain (getUserMedia constraints); this is the second, offline step.
"""

from __future__ import annotations

import io
import math
import sys
import wave
from array import array
from dataclasses import dataclass

MIN_RATE, MAX_RATE = 16_000, 48_000
MAX_SECONDS = 600
MAX_BYTES = 60 * 1024 * 1024
SILENCE_DBFS = -45.0
KEEP_PAUSE_S = 0.15
TARGET_PEAK_DBFS = -1.0
MAX_GAIN_DB = 20.0
FULL = 32767


class AudioError(ValueError):
    """The file cannot be used as narration (the message is shown to the owner)."""


@dataclass(frozen=True)
class Pcm:
    samples: array  # type: ignore[type-arg]  # signed 16-bit mono
    rate: int

    @property
    def seconds(self) -> float:
        return len(self.samples) / self.rate if self.rate else 0.0


def _to_le(samples: array) -> array:  # type: ignore[type-arg]
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def read_wav(data: bytes) -> Pcm:
    if len(data) > MAX_BYTES:
        raise AudioError("The recording is too large (over 60 MB). Record one scene at a time.")
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise AudioError("This is not a WAV file.")
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            channels, width, rate, frames = (
                w.getnchannels(),
                w.getsampwidth(),
                w.getframerate(),
                w.getnframes(),
            )
            if width != 2:
                raise AudioError("Use 16-bit WAV audio.")
            if channels not in (1, 2):
                raise AudioError("Use mono or stereo audio.")
            if not MIN_RATE <= rate <= MAX_RATE:
                raise AudioError("Use a sample rate between 16 and 48 kHz.")
            if frames / rate > MAX_SECONDS:
                raise AudioError("One take can be at most 10 minutes long.")
            raw = w.readframes(frames)
    except (wave.Error, EOFError) as exc:
        raise AudioError("The WAV file is damaged or not PCM audio.") from exc
    samples = array("h")
    samples.frombytes(raw[: len(raw) - len(raw) % 2])
    if sys.byteorder == "big":
        samples.byteswap()
    if channels == 2:
        samples = array("h", ((samples[i] + samples[i + 1]) // 2 for i in range(0, len(samples) - 1, 2)))
    if len(samples) < rate // 4:
        raise AudioError("The take is shorter than a quarter of a second.")
    return Pcm(samples, rate)


def dbfs(level: int) -> float:
    return 20 * math.log10(max(abs(level), 1) / FULL)


def clean(pcm: Pcm) -> Pcm:
    """Trim silence at both ends (keeping a short pause) and bring the peak to −1 dBFS."""
    s = pcm.samples
    threshold = int(FULL * 10 ** (SILENCE_DBFS / 20))
    loud = [i for i in range(0, len(s), max(1, pcm.rate // 100)) if abs(s[i]) > threshold]
    if not loud:
        raise AudioError("The take is silent. Check that the right microphone is selected.")
    pad = int(KEEP_PAUSE_S * pcm.rate)
    start, end = max(0, loud[0] - pad), min(len(s), loud[-1] + pcm.rate // 100 + pad)
    part = s[start:end]
    peak = max(abs(x) for x in part)
    gain = min(10 ** ((TARGET_PEAK_DBFS - dbfs(peak)) / 20), 10 ** (MAX_GAIN_DB / 20))
    out = array("h", (max(-FULL, min(FULL, round(x * gain))) for x in part))
    return Pcm(out, pcm.rate)


def join(a: Pcm, b: Pcm, *, pause_s: float = 0.0) -> Pcm:
    """``a``, a pause of silence, then ``b`` (same sample rate)."""
    if a.rate != b.rate:
        raise AudioError("The parts of a take have different sample rates.")
    gap = array("h", bytes(2 * int(pause_s * a.rate)))
    return Pcm(a.samples + gap + b.samples, a.rate)


def to_wav(pcm: Pcm) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(pcm.rate)
        w.writeframes(_to_le(array("h", pcm.samples)).tobytes())
    return buf.getvalue()


def tone(seconds: float = 1.0, rate: int = 24_000, hz: float = 220.0, level: float = 0.3) -> bytes:
    """A test tone as WAV (tests and the stand-in engine only)."""
    n = int(seconds * rate)
    return to_wav(
        Pcm(array("h", (int(FULL * level * math.sin(2 * math.pi * hz * i / rate)) for i in range(n))), rate)
    )
