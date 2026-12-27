# ruff: noqa: E501  (the sound table is one sound per line)
"""Nature and ambience sounds (Phase 15S step S2, owner request 2026-12-26).

Every sound is TubeForge's own work, made by synthesis only (shaped noise, chirps, pulses): no
samples, no recordings, no models. So the rights are SYSTEM_GENERATED, commercial use OK.
Real recordings (animal calls and so on) come only from the owner's own licensed imports.

- :func:`make` returns a 16-bit mono WAV, 22.05 kHz, about −24 dBFS average (quieter than a music
  bed: ambience sits under the narration and the music).
- Every sound **loops without a seam**. The noise is shaped in the frequency domain over the whole
  length (circular), and events (a chirp, a drop, a crackle) wrap around the end. Played on loop
  under a long video, there is no click or gap.
- Deterministic for a sound, length and seed.
"""

from __future__ import annotations

import io
import wave
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

RATE = 22_050
TARGET_DBFS = -24.0
Rng = np.random.Generator
Wave = npt.NDArray[np.float64]


@dataclass(frozen=True)
class Sound:
    id: str
    label: str
    group: str  # NATURE, WATER, WEATHER, ANIMALS, FIRE, NIGHT
    words: tuple[str, ...]  # script words that suggest this sound (Phase 15S step S4)


SOUNDS: dict[str, Sound] = {
    s.id: s
    for s in (
        Sound("FOREST", "Forest (wind and birds)", "NATURE", ("forest", "woods", "woodland", "trees", "hike", "trail")),
        Sound("JUNGLE", "Jungle", "NATURE", ("jungle", "rainforest", "tropical", "amazon")),
        Sound("SONGBIRDS", "Birds: morning songbirds", "ANIMALS", ("birds", "bird", "morning", "dawn", "sunrise", "garden", "spring")),
        Sound("SPARROWS", "Birds: chirping sparrows", "ANIMALS", ("sparrow", "sparrows", "chirp", "chirping", "park")),
        Sound("OWL", "Birds: owl at night", "ANIMALS", ("owl", "owls")),
        Sound("CRICKETS", "Crickets", "ANIMALS", ("cricket", "crickets", "summer night", "meadow")),
        Sound("INSECTS", "Insects (cicadas)", "ANIMALS", ("insect", "insects", "cicada", "cicadas", "bugs", "heat")),
        Sound("WIND_TREES", "Wind in the trees", "WEATHER", ("wind", "windy", "breeze", "gust", "storm")),
        Sound("WATERFALL", "Waterfall", "WATER", ("waterfall", "waterfalls", "cascade", "falls")),
        Sound("RIVER", "River / stream", "WATER", ("river", "stream", "creek", "brook")),
        Sound("RAIN", "Rain", "WEATHER", ("rain", "raining", "rainy", "drizzle", "monsoon", "wet")),
        Sound("THUNDER", "Thunderstorm", "WEATHER", ("thunder", "thunderstorm", "lightning", "storm")),
        Sound("OCEAN", "Ocean waves", "WATER", ("ocean", "sea", "beach", "waves", "coast", "shore", "island")),
        Sound("CAMPFIRE", "Campfire", "FIRE", ("campfire", "fire", "fireplace", "camping", "flames")),
        Sound("NIGHT", "Night (crickets, owl, soft wind)", "NIGHT", ("night", "midnight", "dark", "moon", "stars", "camping")),
    )
}  # fmt: skip


# ----------------------------------------------------------------------------- building blocks
def _band(rng: Rng, n: int, lo: float, hi: float, tilt: float = 0.0) -> Wave:
    """Noise shaped to lo–hi Hz (soft edges), falling by `tilt` (1 = pink). Loops without a seam."""
    spec = rng.normal(size=n // 2 + 1) + 1j * rng.normal(size=n // 2 + 1)
    f = np.fft.rfftfreq(n, 1 / RATE)
    f[0] = 1.0
    gain = 1 / (1 + (lo / f) ** 4) / (1 + (f / hi) ** 4) / f ** (tilt / 2)
    gain[0] = 0.0
    out = np.fft.irfft(spec * gain, n)
    return out / (np.std(out) or 1.0)


def _swell(rng: Rng, n: int, hz: float, floor: float = 0.0) -> Wave:
    """A slow loudness curve between `floor` and 1, changing about `hz` times a second. Loops."""
    s = _band(rng, n, hz / 8, hz)
    s = (s - s.min()) / ((s.max() - s.min()) or 1.0)
    return floor + (1 - floor) * s


def _add(out: Wave, at: int, sig: Wave) -> None:
    """Add a sound event at sample `at`, wrapping round the end (so the loop has no seam)."""
    idx = (at + np.arange(len(sig))) % len(out)
    np.add.at(out, idx, sig)


def _whole(hz: float, n: int) -> float:
    """`hz` rounded to a whole number of cycles in n samples, so a steady pulse loops without a seam."""
    span = n / RATE
    return max(1, round(hz * span)) / span


def _tone(f0: float, f1: float, dur: float, attack: float = 0.01, decay: float = 6.0) -> Wave:
    """A sine gliding from f0 to f1 Hz, with a quick attack and an exponential tail."""
    t = np.arange(int(dur * RATE)) / RATE
    freq = f0 + (f1 - f0) * t / dur
    phase = 2 * np.pi * np.cumsum(freq) / RATE
    env = np.minimum(1.0, t / attack) * np.exp(-t * decay / dur)
    out: Wave = np.sin(phase) * env
    return out


def _events(rng: Rng, seconds: float, every: float) -> list[float]:
    """Start times (s) of events about `every` seconds apart (randomly spaced)."""
    times: list[float] = []
    at = float(rng.uniform(0, every))
    while at < seconds:
        times.append(at)
        at += float(rng.exponential(every)) + every * 0.2
    return times


# -------------------------------------------------------------------------------- the sounds
def _songbirds(rng: Rng, n: int, density: float = 1.0) -> Wave:
    out = np.zeros(n)
    for at in _events(rng, n / RATE, 2.5 / density):
        base = rng.uniform(2200, 4800)
        t = at
        for _ in range(int(rng.integers(3, 9))):  # a phrase of quick notes
            d = rng.uniform(0.05, 0.16)
            f1 = base * rng.uniform(0.8, 1.35)
            _add(out, int(t * RATE), rng.uniform(0.4, 1.0) * _tone(base, f1, d, 0.005, 3.0))
            base = f1 if 1800 < f1 < 6500 else base
            t += d + rng.uniform(0.02, 0.09)
    return out


def _sparrows(rng: Rng, n: int) -> Wave:
    out = np.zeros(n)
    for at in _events(rng, n / RATE, 0.35):
        f = rng.uniform(3500, 6000)
        _add(
            out,
            int(at * RATE),
            rng.uniform(0.3, 1.0) * _tone(f, f * rng.uniform(0.7, 0.9), rng.uniform(0.03, 0.07), 0.003, 4.0),
        )
    return out


def _owl(rng: Rng, n: int) -> Wave:
    out = np.zeros(n)
    for at in _events(rng, n / RATE, 9.0):
        f = rng.uniform(340, 430)
        t = at
        for d in (0.35, 0.18, 0.6):  # "hoo, hu-hoooo"
            _add(out, int(t * RATE), 0.8 * _tone(f * 1.04, f, d, 0.08, 2.0))
            t += d + 0.12
    return out


def _crickets(rng: Rng, n: int) -> Wave:
    t = np.arange(n) / RATE
    out = np.zeros(n)
    for _ in range(3):  # three crickets, slightly different pitch and rhythm
        f = _whole(rng.uniform(4200, 5200), n)
        rate = _whole(rng.uniform(1.6, 2.4), n)  # chirps a second
        pulses = (np.sin(2 * np.pi * _whole(30, n) * t) > 0.3) * ((t * rate) % 1 < 0.22)
        out += rng.uniform(0.5, 1.0) * pulses * np.sin(2 * np.pi * f * t)
    return out


def _insects(rng: Rng, n: int) -> Wave:
    t = np.arange(n) / RATE
    buzz = _band(rng, n, 4500, 7500) * (0.6 + 0.4 * np.sin(2 * np.pi * _whole(160, n) * t))
    return buzz * _swell(rng, n, 0.15, 0.3)


def _wind(rng: Rng, n: int) -> Wave:
    gust = _swell(rng, n, 0.12, 0.15)
    leaves = _band(rng, n, 1500, 6000) * _swell(rng, n, 0.6, 0.2)
    return _band(rng, n, 200, 1500, 1.0) * gust + 0.35 * leaves * gust


def _waterfall(rng: Rng, n: int) -> Wave:
    return _band(rng, n, 80, 7000, 0.8) * _swell(rng, n, 0.3, 0.85)


def _river(rng: Rng, n: int) -> Wave:
    out = 0.8 * _band(rng, n, 200, 3500, 0.7) * _swell(rng, n, 0.4, 0.6)
    for at in _events(rng, n / RATE, 0.12):  # bubbling
        f = rng.uniform(300, 1100)
        _add(
            out,
            int(at * RATE),
            rng.uniform(0.2, 0.6) * _tone(f, f * rng.uniform(1.2, 1.8), rng.uniform(0.02, 0.06), 0.002, 5.0),
        )
    return out


def _rain(rng: Rng, n: int) -> Wave:
    out = _band(rng, n, 500, 9000, 0.3) * _swell(rng, n, 0.08, 0.7)
    drop = np.diff(_band(rng, 400, 1500, 8000), prepend=0.0) * np.exp(-np.arange(400) / 60)
    for at in _events(rng, n / RATE, 0.03):
        _add(out, int(at * RATE), rng.uniform(0.2, 1.2) * drop)
    return out


def _thunder(rng: Rng, n: int) -> Wave:
    out = 0.6 * _rain(rng, n)
    for at in _events(rng, n / RATE, 18.0):
        d = int(rng.uniform(3.0, 6.0) * RATE)
        t = np.arange(d) / RATE
        rumble = _band(rng, d, 25, 260, 1.0) * np.exp(-t / rng.uniform(0.8, 1.6)) * np.minimum(1, t / 0.05)
        crack = _band(rng, d, 800, 5000) * np.exp(-t / 0.08)
        _add(out, int(at * RATE), rng.uniform(2.0, 3.5) * rumble + rng.uniform(0.3, 1.0) * crack)
    return out


def _ocean(rng: Rng, n: int) -> Wave:
    t = np.arange(n) / RATE
    period = rng.uniform(7.0, 10.0)
    cycles = max(1, round(n / RATE / period))  # whole waves in the length, so it loops
    wave_env = (0.5 - 0.5 * np.cos(2 * np.pi * cycles * t / (n / RATE))) ** 2
    surf = _band(rng, n, 100, 2500, 0.9) * (0.15 + 0.85 * wave_env)
    hiss = _band(rng, n, 2000, 8000) * np.roll(wave_env, int(0.8 * RATE)) * 0.35
    return surf + hiss


def _campfire(rng: Rng, n: int) -> Wave:
    out = 1.0 * _band(rng, n, 40, 400, 1.0) * _swell(rng, n, 0.5, 0.6)
    out += 0.25 * _band(rng, n, 1500, 6000) * _swell(rng, n, 2.0, 0.2)  # hiss of the flames
    pop = _band(rng, 300, 1000, 8000) * np.exp(-np.arange(300) / 25)
    for at in _events(rng, n / RATE, 0.09):
        _add(out, int(at * RATE), rng.uniform(0.3, 1.4) ** 2 * pop)
    return out


def _forest(rng: Rng, n: int) -> Wave:
    return 0.7 * _wind(rng, n) + 1.2 * _songbirds(rng, n, density=0.6)


def _jungle(rng: Rng, n: int) -> Wave:
    out = 0.5 * _insects(rng, n) + 1.0 * _songbirds(rng, n, density=1.2) + 0.3 * _band(rng, n, 100, 1200, 1.0)
    for at in _events(rng, n / RATE, 7.0):  # a distant two-note call
        f = rng.uniform(700, 1200)
        _add(out, int(at * RATE), 0.6 * _tone(f, f * 1.5, 0.25, 0.02, 2.5))
        _add(out, int((at + 0.3) * RATE), 0.6 * _tone(f * 1.5, f, 0.3, 0.02, 2.5))
    return out


def _night(rng: Rng, n: int) -> Wave:
    return 0.8 * _crickets(rng, n) + 0.9 * _owl(rng, n) + 0.25 * _wind(rng, n)


MAKERS: dict[str, Callable[[Rng, int], Wave]] = {
    "FOREST": _forest, "JUNGLE": _jungle, "SONGBIRDS": _songbirds, "SPARROWS": _sparrows, "OWL": _owl,
    "CRICKETS": _crickets, "INSECTS": _insects, "WIND_TREES": _wind, "WATERFALL": _waterfall,
    "RIVER": _river, "RAIN": _rain, "THUNDER": _thunder, "OCEAN": _ocean, "CAMPFIRE": _campfire,
    "NIGHT": _night,
}  # fmt: skip
assert set(MAKERS) == set(SOUNDS)


def make(sound_id: str, seconds: float = 60.0, seed: int = 1) -> bytes:
    """An original ambience sound: 16-bit mono WAV, 22.05 kHz, about −24 dBFS, loops without a seam."""
    maker = MAKERS.get(sound_id)
    if maker is None:
        raise ValueError(f"unknown sound {sound_id!r}")
    seconds = max(10.0, min(300.0, seconds))
    n = int(seconds * RATE)
    out = maker(np.random.default_rng(seed), n)
    out = out - float(np.mean(out))
    rms = float(np.sqrt(np.mean(out**2))) or 1.0
    out *= 10 ** (TARGET_DBFS / 20) / rms
    peak = float(np.max(np.abs(out)))
    if peak > 0.9:  # thunder and fire pops: turn the whole sound down rather than clip
        out *= 0.9 / peak
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((out * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def suggest(text: str) -> list[str]:
    """Sounds that the words of a scene suggest, best first (Phase 15S step S4: local rules, no AI)."""
    low = f" {text.lower()} "
    hits: list[tuple[int, str]] = []
    for s in SOUNDS.values():
        score = sum(low.count(f" {w} ") + low.count(f" {w},") + low.count(f" {w}.") for w in s.words)
        if score:
            hits.append((score, s.id))
    return [sid for _, sid in sorted(hits, key=lambda h: (-h[0], h[1]))]
