# ruff: noqa: E501  (the mood table is one mood per line)
"""Background music (Phase 8 step D, owner request 2026-11-28): TubeForge-made music beds and checks
for imported tracks.

- :func:`bed` composes an original, loop-friendly bed for a mood from simple synthesis (chord pads,
  a soft pulse, a low drone, and for some moods a plucked arpeggio and bells): no samples, no
  models, so it is TubeForge's own work (SYSTEM_GENERATED rights, commercial use OK).
  Deterministic for a mood, variation and seed.
- Phase 15S step S1 (owner request 2026-12-26): 17 moods, each in 3 variations (1 = as written;
  2 = two semitones higher and a little faster, with an arpeggio; 3 = three semitones lower, slower,
  no pulse, more drone).
- :func:`sniff` recognises the files the owner may import (WAV, MP3, OGG). Phase 9 mixes the chosen
  track under the narration (−10 dB ducking, VIDEO_PRODUCTION_SPEC §7) with ffmpeg.
"""

from __future__ import annotations

import io
import wave
from dataclasses import dataclass, replace

import numpy as np

RATE = 22_050
MAX_IMPORT_BYTES = 40 * 1024 * 1024


@dataclass(frozen=True)
class Mood:
    id: str
    label: str
    bpm: int
    chords: tuple[tuple[float, ...], ...]  # semitones from A3 (220 Hz)
    pulse: float  # 0 = no rhythmic pulse
    drone: float  # level of a low drone
    brightness: float  # level of the upper harmonics
    arp: float = 0.0  # level of a plucked arpeggio (half beats, the chord an octave up)
    bell: float = 0.0  # level of a soft bell on each bar


# One mood per line (table style).
MOODS: dict[str, Mood] = {
    m.id: m
    for m in (
        Mood("CALM_DOCUMENTARY", "Calm documentary", 60, ((0, 3, 7, 12), (-4, 0, 3, 8), (-2, 2, 5, 10), (-5, -1, 2, 7)), 0.0, 0.25, 0.15),
        Mood("INSPIRING", "Inspiring", 84, ((3, 7, 10, 15), (-2, 2, 5, 10), (0, 3, 7, 12), (-4, 0, 3, 8)), 0.25, 0.1, 0.3),
        Mood("UPBEAT", "Upbeat", 112, ((3, 7, 10, 15), (8, 12, 15, 20), (5, 8, 12, 17), (-2, 2, 5, 10)), 0.5, 0.0, 0.35),
        Mood("SUSPENSE", "Suspense", 70, ((0, 3, 6, 12), (-1, 2, 6, 11), (0, 3, 6, 12), (1, 4, 7, 13)), 0.15, 0.45, 0.1),
        Mood("NEUTRAL", "Neutral background", 76, ((0, 4, 7, 12), (5, 9, 12, 17), (7, 11, 14, 19), (0, 4, 7, 12)), 0.1, 0.1, 0.2),
        # Phase 15S step S1 (owner request 2026-12-26)
        Mood("FEAR_HORROR", "Fear / horror", 52, ((0, 3, 6, 9), (1, 4, 7, 10), (0, 1, 6, 7), (-1, 3, 6, 9)), 0.1, 0.7, 0.05, 0.0, 0.15),
        Mood("HAPPY", "Happy", 104, ((0, 4, 7, 12), (5, 9, 12, 17), (7, 11, 14, 19), (0, 4, 7, 12)), 0.35, 0.0, 0.4, 0.4, 0.25),
        Mood("SAD", "Sad", 58, ((0, 3, 7, 12), (-4, 0, 3, 8), (-7, -3, 0, 5), (-5, -2, 2, 7)), 0.0, 0.2, 0.1, 0.2, 0.0),
        Mood("EPIC", "Epic", 90, ((0, 3, 7, 12), (-4, 0, 3, 8), (-9, -5, -2, 3), (-2, 2, 5, 10)), 0.45, 0.5, 0.35, 0.0, 0.2),
        Mood("MYSTERY", "Mystery", 66, ((0, 3, 7, 11), (2, 5, 9, 12), (-1, 3, 6, 10), (0, 3, 7, 11)), 0.1, 0.35, 0.2, 0.15, 0.3),
        Mood("ACTION", "Action", 128, ((0, 3, 7, 12), (-2, 2, 5, 10), (-4, 0, 3, 8), (-2, 2, 5, 10)), 0.7, 0.3, 0.3, 0.3, 0.0),
        Mood("ROMANTIC", "Romantic", 72, ((0, 4, 7, 11), (-3, 0, 4, 9), (5, 9, 12, 16), (7, 11, 14, 17)), 0.0, 0.1, 0.25, 0.35, 0.1),
        Mood("RELAXING", "Relaxing / meditation", 50, ((0, 7, 12, 16), (5, 12, 17, 21), (0, 7, 12, 16), (-3, 4, 9, 12)), 0.0, 0.4, 0.1, 0.0, 0.2),
        Mood("PLAYFUL", "Playful", 116, ((0, 4, 7, 12), (2, 5, 9, 14), (7, 11, 14, 17), (0, 4, 7, 12)), 0.45, 0.0, 0.3, 0.5, 0.4),
        Mood("LUXURY", "Luxury", 70, ((0, 4, 7, 11), (5, 9, 12, 16), (-3, 0, 4, 7), (2, 5, 9, 12)), 0.15, 0.15, 0.2, 0.2, 0.2),
        Mood("TECH", "Tech", 104, ((0, 3, 7, 10), (-2, 2, 5, 9), (-4, 0, 3, 7), (-5, -2, 2, 5)), 0.55, 0.15, 0.25, 0.5, 0.0),
        Mood("MOTIVATIONAL", "Motivational", 96, ((0, 4, 7, 12), (-3, 0, 4, 9), (-7, -3, 0, 5), (-5, -1, 2, 7)), 0.4, 0.15, 0.35, 0.3, 0.1),
    )
}  # fmt: skip


def _hz(semitone: float, base: float = 220.0) -> float:
    return float(base * 2 ** (semitone / 12))


VARIATIONS = (1, 2, 3)


def varied(mood: Mood, variation: int) -> Mood:
    """The mood as played in one of its 3 variations (see the module notes)."""
    if variation not in VARIATIONS:
        raise ValueError(f"variation must be 1, 2 or 3, not {variation!r}")
    if variation == 1:
        return mood
    up = 2 if variation == 2 else -3
    chords = tuple(tuple(n + up for n in c) for c in mood.chords)
    if variation == 2:
        return replace(mood, bpm=round(mood.bpm * 1.08), chords=chords, arp=max(mood.arp, 0.25))
    return replace(
        mood, bpm=round(mood.bpm * 0.92), chords=chords, pulse=0.0, drone=min(1.0, mood.drone + 0.2)
    )


def bed(mood_id: str, seconds: float = 60.0, seed: int = 1, variation: int = 1) -> bytes:
    """An original music bed: 16-bit mono WAV, 22.05 kHz, −18 dBFS average (sits under the narration)."""
    base = MOODS.get(mood_id)
    if base is None:
        raise ValueError(f"unknown mood {mood_id!r}")
    mood = varied(base, variation)
    seconds = max(10.0, min(300.0, seconds))
    rng = np.random.default_rng(seed if variation == 1 else seed * 1000 + variation)
    n = int(seconds * RATE)
    t = np.arange(n) / RATE
    out = np.zeros(n)
    bar = 4 * 60 / mood.bpm
    chord_len = 2 * bar
    for i, start in enumerate(np.arange(0, seconds, chord_len)):
        chord = mood.chords[i % len(mood.chords)]
        a, b = int(start * RATE), min(n, int((start + chord_len + 1.0) * RATE))  # 1 s overlap
        seg = t[a:b] - start
        env = np.minimum(1.0, seg / 1.5) * np.minimum(1.0, np.maximum(0.0, (chord_len + 1.0 - seg) / 1.5))
        for note in chord:
            f = _hz(note) * (1 + rng.uniform(-0.002, 0.002))  # a little detune: warmer
            tone = np.sin(2 * np.pi * f * seg) + mood.brightness * np.sin(2 * np.pi * 2 * f * seg) / 2
            out[a:b] += 0.18 * env * tone
        if mood.drone:
            out[a:b] += mood.drone * 0.25 * env * np.sin(2 * np.pi * _hz(chord[0], 110.0) * seg)
        if mood.arp:  # plucked notes on half beats, the chord an octave up
            step = 30 / mood.bpm
            for k, at in enumerate(np.arange(start, min(seconds, start + chord_len), step)):
                p, q = int(at * RATE), min(n, int((at + 1.2) * RATE))
                u = t[p:q] - at
                f = _hz(chord[k % len(chord)] + 12)
                out[p:q] += mood.arp * 0.09 * np.exp(-u * 5) * np.sin(2 * np.pi * f * u)
        if mood.bell:  # a soft bell (inharmonic partial) at the start of each bar
            for at in np.arange(start, min(seconds, start + chord_len), bar):
                p, q = int(at * RATE), min(n, int((at + 3.0) * RATE))
                u = t[p:q] - at
                f = _hz(chord[-1] + 24)
                ring = np.sin(2 * np.pi * f * u) + 0.4 * np.sin(2 * np.pi * 2.76 * f * u)
                out[p:q] += mood.bell * 0.05 * np.exp(-u * 1.6) * ring
    if mood.pulse:
        beat = 60 / mood.bpm
        phase = (t % beat) / beat
        click = np.exp(-phase * 18) * np.sin(2 * np.pi * 880 * t) * 0.15
        out += mood.pulse * click
    fade = int(min(2.0, seconds / 10) * RATE)
    out[:fade] *= np.linspace(0, 1, fade)
    out[-fade:] *= np.linspace(1, 0, fade)
    rms = float(np.sqrt(np.mean(out**2))) or 1.0
    out *= 10 ** (-18 / 20) / rms
    out = np.clip(out, -0.95, 0.95)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((out * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def sniff(data: bytes) -> str | None:
    """The audio type of an imported music file, or None."""
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return "audio/mpeg"
    if data[:4] == b"OggS":
        return "audio/ogg"
    return None


def wav_seconds(data: bytes) -> float | None:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            return w.getnframes() / w.getframerate()
    except (wave.Error, EOFError):
        return None
