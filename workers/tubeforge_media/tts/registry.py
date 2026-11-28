"""TTS voice licence registry (ADR-0008, ADR-0033).

Every voice TubeForge can speak with is an entry in ``voices.json`` with its licence, its source and
a commercial-use flag. The rules, in one place:

- ``commercial_use`` ``NO`` or ``UNVERIFIED``: never on a monetised channel.
- ``listening_check``: the owner listens to the voice and accepts it before any video uses it
  (Urdu voices: an automatic check cannot judge Urdu pronunciation).
- The voice must speak the channel's language, and its files must be installed (``fetch-voices``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any, Literal

REGISTRY_FILE = Path(__file__).with_name("voices.json")
Commercial = Literal["OK", "NO", "UNVERIFIED"]


@dataclass(frozen=True)
class ModelFile:
    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Engine:
    code: str
    label: str
    licence: str
    licence_url: str
    package: str
    files: tuple[ModelFile, ...]


@dataclass(frozen=True)
class Voice:
    id: str
    engine: str
    engine_voice: str
    lang_code: str
    language: str
    label: str
    licence: str
    licence_url: str
    commercial_use: Commercial
    listening_check: bool
    files: tuple[ModelFile, ...] = field(default_factory=tuple)
    speaker: int | None = None  # a multi-speaker Piper model's speaker id
    attribution: str | None = None  # credit line the licence asks for (CC BY)


def _files(raw: dict[str, Any] | None) -> tuple[ModelFile, ...]:
    return tuple(
        ModelFile(name, str(f["url"]), int(f["size"]), str(f["sha256"])) for name, f in (raw or {}).items()
    )


@cache
def load() -> tuple[dict[str, Engine], dict[str, Voice]]:
    data = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
    engines = {
        code: Engine(code, e["label"], e["licence"], e["licence_url"], e["package"], _files(e.get("files")))
        for code, e in data["engines"].items()
    }
    voices = {
        v["id"]: Voice(
            id=v["id"],
            engine=v["engine"],
            engine_voice=v["engine_voice"],
            lang_code=v["lang_code"],
            language=v["language"],
            label=v["label"],
            licence=v["licence"],
            licence_url=v["licence_url"],
            commercial_use=v["commercial_use"],
            listening_check=bool(v["listening_check"]),
            files=_files(v.get("files")),
            speaker=v.get("speaker"),
            attribution=v.get("attribution"),
        )
        for v in data["voices"]
    }
    return engines, voices


def engines() -> dict[str, Engine]:
    return load()[0]


def voices() -> dict[str, Voice]:
    return load()[1]


def get(voice_id: str) -> Voice | None:
    return voices().get(voice_id)


def for_language(language: str) -> list[Voice]:
    return [v for v in voices().values() if v.language == language]


def files_for(voice: Voice) -> tuple[ModelFile, ...]:
    """Every file the voice needs: the engine's shared files and its own."""
    return engines()[voice.engine].files + voice.files


def blocked_reason(
    voice: Voice,
    *,
    language: str,
    monetised: bool,
    accepted: bool,
) -> str | None:
    """Why this voice cannot narrate on this channel (None = it can). ``accepted``: the owner listened
    to the voice and accepted it (only asked for voices with ``listening_check``)."""
    if voice.language != language:
        return f"{voice.label} does not speak this channel's language."
    if monetised and voice.commercial_use != "OK":
        why = (
            "does not allow commercial use"
            if voice.commercial_use == "NO"
            else "is not confirmed for commercial use"
        )
        return f"The licence of {voice.label} {why}, and this channel is monetised."
    if voice.listening_check and not accepted:
        return f"Listen to {voice.label} first and accept it if it sounds right."
    return None


def default_voice(language: str, *, monetised: bool, accepted: set[str]) -> Voice | None:
    """The first usable voice for the language (registry order), or None."""
    for voice in for_language(language):
        if (
            blocked_reason(voice, language=language, monetised=monetised, accepted=voice.id in accepted)
            is None
        ):
            return voice
    return None


# ------------------------------------------------------------------------- styles and the clone
@dataclass(frozen=True)
class Style:
    """A narration style preset (Phase 8 D, owner request): how fast, how long the pauses, and a
    tip for reading it yourself. Applied to TubeForge's voices and to your cloned voice."""

    id: str
    label: str
    speed: float
    pause_s: float
    tip: str


@dataclass(frozen=True)
class CloneEngine:
    label: str
    licence: str
    licence_url: str
    packages: tuple[str, ...]
    no_deps_packages: tuple[str, ...]
    files: tuple[ModelFile, ...]


@cache
def _raw() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
    return data


def styles() -> dict[str, Style]:
    return {
        s["id"]: Style(s["id"], s["label"], float(s["speed"]), float(s["pause_s"]), s["tip"])
        for s in _raw()["styles"]
    }


def style(style_id: str | None) -> Style:
    return styles().get(style_id or "NONE") or styles()["NONE"]


def clone_engine() -> CloneEngine:
    c = _raw()["clone"]
    return CloneEngine(
        c["label"], c["licence"], c["licence_url"], tuple(c["packages"]), tuple(c["no_deps_packages"]),
        _files(c["files"]),
    )  # fmt: skip
