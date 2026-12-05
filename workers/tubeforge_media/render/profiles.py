"""Render presets (VIDEO_PRODUCTION_SPEC §2). A proxy is half the target size, fast and not normalised."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any, Literal

Kind = Literal["PROXY", "FINAL"]


@dataclass(frozen=True)
class Preset:
    name: str
    kind: Kind
    width: int
    height: int
    fps: int
    crf: int
    x264_preset: str
    audio_kbps: int
    normalise: bool
    lufs: float = -14.0
    true_peak: float = -1.0
    lra: float = 11.0
    ram_mb: int = 1500  # free RAM needed before this render starts (the RAM guard)

    def key(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()

    def dump(self) -> dict[str, Any]:
        return asdict(self)


#: profile → (width, height, crf, x264 preset)
PROFILES: dict[str, tuple[int, int, int, str]] = {
    "LONG_1080": (1920, 1080, 20, "faster"),
    "LONG_720": (1280, 720, 21, "veryfast"),
    "SHORT_1080": (1080, 1920, 20, "faster"),
}
DEFAULT = {"LONG": "LONG_1080", "SHORT": "SHORT_1080"}


def _even(x: float) -> int:
    return max(2, round(x / 2) * 2)


def preset_for(kind: Kind, render_profile: dict[str, Any] | None, fmt: str, fps: int = 30) -> Preset:
    profile = dict(render_profile or {})
    name = str(profile.get("profile") or DEFAULT.get(fmt, "LONG_1080"))
    if name not in PROFILES or (fmt == "SHORT") != name.startswith("SHORT"):
        name = DEFAULT.get(fmt, "LONG_1080")
    w, h, crf, speed = PROFILES[name]
    lufs = float(profile.get("loudness_lufs", -14.0))
    if kind == "PROXY":
        return Preset(
            f"PROXY_{name}",
            "PROXY",
            _even(w / 2),
            _even(h / 2),
            fps,
            28,
            "ultrafast",
            96,
            False,
            lufs=lufs,
            ram_mb=1000,
        )
    return Preset(
        name, "FINAL", w, h, fps, crf, speed, 192, True, lufs=lufs, ram_mb=2500 if h * w > 1e6 else 1800
    )
