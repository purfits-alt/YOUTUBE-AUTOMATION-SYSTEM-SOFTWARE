"""Speak text with an installed voice (ADR-0008, ADR-0033).

The engines run in their **own Python environment** (``<data>/tools/tts``, made by
``tubeforge-admin fetch-voices``) and as a **separate process**: TubeForge never imports them. Piper's
engine is GPL-3.0 and Kokoro's text front end uses eSpeak NG (GPL-3.0); running them as separate
programs keeps TubeForge's own code apart from them. Arguments are an argv list (the install path
has spaces) and the text goes through a file, never a shell.

Tests and the e2e setup replace the engine with :func:`use_engine` (a stand-in that makes a tone).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from tubeforge_media.tts.registry import Voice, files_for

TIMEOUT_S = 600
#: A replacement engine (tests): (voice, text, speed) → WAV bytes.
SpeakFn = Callable[[Voice, str, float], bytes]
_override: SpeakFn | None = None


class TtsError(RuntimeError):
    """The voice could not speak (the message is shown to the owner)."""


def use_engine(fn: SpeakFn | None) -> None:
    global _override
    _override = fn


def tools_dir(data_dir: Path) -> Path:
    return data_dir / "tools" / "tts"


def models_dir(data_dir: Path) -> Path:
    return data_dir / "models" / "tts"


def _bin(data_dir: Path, name: str) -> Path:
    scripts = "Scripts" if os.name == "nt" else "bin"
    suffix = ".exe" if os.name == "nt" else ""
    return tools_dir(data_dir) / "venv" / scripts / f"{name}{suffix}"


def python_bin(data_dir: Path) -> Path:
    return _bin(data_dir, "python")


def missing_files(data_dir: Path, voice: Voice) -> list[str]:
    """Files the voice still needs (checked by size; ``fetch-voices`` checked the sha256)."""
    out = []
    for f in files_for(voice):
        path = models_dir(data_dir) / f.name
        if not path.is_file() or path.stat().st_size != f.size:
            out.append(f.name)
    return out


def installed(data_dir: Path, voice: Voice) -> bool:
    if _override is not None:
        return True
    engine = "piper" if voice.engine == "PIPER" else "python"
    return _bin(data_dir, engine).is_file() and not missing_files(data_dir, voice)


def command(data_dir: Path, voice: Voice, text_file: Path, out_file: Path, speed: float) -> list[str]:
    """The argv list that makes ``out_file`` (a WAV) from the text in ``text_file``."""
    models = models_dir(data_dir)
    if voice.engine == "PIPER":
        return [
            str(_bin(data_dir, "piper")),
            "--model", str(models / f"{voice.engine_voice}.onnx"),
            "--config", str(models / f"{voice.engine_voice}.onnx.json"),
            "--input-file", str(text_file),
            "--output-file", str(out_file),
            "--length-scale", f"{1 / speed:.3f}",
            "--sentence-silence", "0.25",
            *(["--speaker", str(voice.speaker)] if voice.speaker is not None else []),
        ]  # fmt: skip
    if voice.engine == "KOKORO":
        job = {
            "model": str(models / "kokoro-v1.0.int8.onnx"),
            "voices": str(models / "voices-v1.0.bin"),
            "voice": voice.engine_voice,
            "lang": voice.lang_code,
            "speed": speed,
            "text_file": str(text_file),
            "out": str(out_file),
        }
        return [str(python_bin(data_dir)), str(Path(__file__).with_name("kokoro_runner.py")), json.dumps(job)]
    raise TtsError(f"Unknown engine {voice.engine}.")


def speak(data_dir: Path, voice: Voice, text: str, speed: float = 1.0) -> bytes:
    """WAV bytes of ``text`` in ``voice`` (speed 0.8–1.2)."""
    speed = min(1.2, max(0.8, speed))
    clean = " ".join(text.split())
    if not clean:
        raise TtsError("There is no text to speak.")
    if _override is not None:
        return _override(voice, clean, speed)
    if not installed(data_dir, voice):
        raise TtsError(
            f"{voice.label} is not installed yet. Run setup again (it downloads the free voices), "
            "or record the narration yourself."
        )
    with tempfile.TemporaryDirectory(prefix="tubeforge-tts-") as tmp:
        text_file, out_file = Path(tmp) / "text.txt", Path(tmp) / "out.wav"
        text_file.write_text(clean + "\n", encoding="utf-8")
        argv = command(data_dir, voice, text_file, out_file, speed)
        try:
            done = subprocess.run(  # noqa: S603 - argv list built above, no shell
                argv, capture_output=True, timeout=TIMEOUT_S, check=False, stdin=subprocess.DEVNULL
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise TtsError(f"{voice.label} could not start or took too long: {exc}") from exc
        if done.returncode != 0 or not out_file.is_file():
            detail = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or ["no output"]
            raise TtsError(f"{voice.label} failed: {detail[0][:300]}")
        return out_file.read_bytes()


if (
    __name__ == "__main__"
):  # pragma: no cover - manual check: python -m tubeforge_media.tts.engines <data> <voice>
    from tubeforge_media.tts.registry import get

    found = get(sys.argv[2])
    assert found is not None
    sys.stdout.buffer.write(
        speak(Path(sys.argv[1]), found, " ".join(sys.argv[3:]) or "Hello from TubeForge.")
    )
