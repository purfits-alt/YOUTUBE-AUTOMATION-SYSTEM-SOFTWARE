"""Two-pass loudness normalisation (EBU R128 ``loudnorm``) and loudness measurement."""

from __future__ import annotations

import json
import re
from pathlib import Path

from tubeforge_media.render.profiles import Preset
from tubeforge_media.render.tools import Ffmpeg, RenderError, Runner

_JSON = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.S)


def _parse(log: str) -> dict[str, float]:
    found = _JSON.findall(log)
    if not found:
        raise RenderError("The loudness measurement could not be read.")
    raw = json.loads(found[-1])
    out: dict[str, float] = {}
    for k, v in raw.items():
        try:
            out[k] = float(v)
        except (TypeError, ValueError):
            continue
    return out


def measure(
    tools: Ffmpeg, path: Path, *, run: Runner, lufs: float = -14.0, tp: float = -1.0, lra: float = 11.0
) -> dict[str, float]:
    """Integrated loudness (``input_i``), true peak (``input_tp``) and range of a file."""
    log = run(
        [
            tools.ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-nostats",
            "-i",
            str(path),
            "-vn",
            "-af",
            f"loudnorm=I={lufs}:TP={tp}:LRA={lra}:print_format=json",
            "-f",
            "null",
            "-",
        ]
    )
    return _parse(log)


def normalise(tools: Ffmpeg, src: Path, out: Path, preset: Preset, *, run: Runner) -> dict[str, float]:
    """Pass 1 measures, pass 2 applies (linear when possible) and encodes AAC 48 kHz."""
    i, tp, lra = preset.lufs, preset.true_peak, preset.lra
    m = measure(tools, src, run=run, lufs=i, tp=tp, lra=lra)
    if m.get("input_i", -70.0) <= -69.0:  # silence: nothing to normalise
        args = "anull"
    else:
        args = (
            f"loudnorm=I={i}:TP={tp}:LRA={lra}:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
            f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
            f":offset={m.get('target_offset', 0.0)}:linear=true:print_format=summary"
        )
    run(
        [
            tools.ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-af",
            f"{args},aresample=48000",
            "-c:a",
            "aac",
            "-b:a",
            f"{preset.audio_kbps}k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(out),
        ]
    )
    return {
        "measured_lufs": m.get("input_i", -70.0),
        "measured_true_peak": m.get("input_tp", -70.0),
        "target_lufs": i,
    }
