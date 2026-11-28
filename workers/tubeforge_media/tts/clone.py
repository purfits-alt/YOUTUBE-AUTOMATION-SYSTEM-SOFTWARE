"""The owner's own voice clone (ADR-0019, Phase 8 step D): OpenVoice V2 tone-colour conversion of a
TTS take, plus the two consent checks (the one-time code read aloud, same speaker as the samples).

Like the TTS engines, it runs in the separate TTS environment as a separate program
(``clone_runner.py``). Nothing here ever reaches the internet or a cloud provider. Tests replace the
three steps with :func:`use_clone`.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from tubeforge_media.tts.engines import TIMEOUT_S, TtsError, models_dir, python_bin
from tubeforge_media.tts.registry import clone_engine


@dataclass(frozen=True)
class Embedding:
    values: tuple[float, ...]
    shape: tuple[int, ...]

    def to_bytes(self) -> bytes:
        return json.dumps({"values": self.values, "shape": self.shape}).encode()

    @staticmethod
    def from_bytes(data: bytes) -> Embedding:
        raw = json.loads(data)
        return Embedding(tuple(float(v) for v in raw["values"]), tuple(int(s) for s in raw["shape"]))


@dataclass
class StandIn:
    embed: Callable[[Sequence[bytes]], Embedding]
    convert: Callable[[bytes, Embedding], bytes]
    stt: Callable[[bytes, str], str]


_override: StandIn | None = None


def use_clone(stand_in: StandIn | None) -> None:
    global _override
    _override = stand_in


def converter_dir(data_dir: Path) -> Path:
    return models_dir(data_dir) / "openvoice"


def installed(data_dir: Path) -> bool:
    if _override is not None:
        return True
    files = clone_engine().files
    ok = all((models_dir(data_dir) / f.name).is_file() for f in files)
    return ok and python_bin(data_dir).is_file()


def _run(data_dir: Path, job: dict[str, object]) -> str:
    if not installed(data_dir):
        raise TtsError("Your voice clone is not installed yet. Run setup again with the voice clone option.")
    runner = str(Path(__file__).with_name("clone_runner.py"))
    try:
        done = subprocess.run(  # noqa: S603 - argv list, no shell
            [str(python_bin(data_dir)), runner, json.dumps(job)],
            capture_output=True, timeout=TIMEOUT_S, check=False, stdin=subprocess.DEVNULL,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TtsError(f"The voice clone could not start or took too long: {exc}") from exc
    if done.returncode != 0:
        tail = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or ["no output"]
        raise TtsError(f"The voice clone failed: {tail[0][:300]}")
    return done.stdout.decode("utf-8", "replace").strip().splitlines()[-1] if done.stdout else ""


def embed(data_dir: Path, wavs: Sequence[bytes]) -> Embedding:
    """The owner's tone-colour embedding from their live samples."""
    if _override is not None:
        return _override.embed(wavs)
    with tempfile.TemporaryDirectory(prefix="tubeforge-voice-") as tmp:
        paths = []
        for i, data in enumerate(wavs):
            path = Path(tmp) / f"s{i}.wav"
            path.write_bytes(data)
            paths.append(str(path))
        out = json.loads(
            _run(data_dir, {"cmd": "embed", "converter": str(converter_dir(data_dir)), "wavs": paths})
        )
    return Embedding(tuple(out["embedding"]), tuple(out["shape"]))


def convert(data_dir: Path, take: bytes, target: Embedding) -> bytes:
    """A TTS take re-voiced with the owner's tone colour."""
    if _override is not None:
        return _override.convert(take, target)
    with tempfile.TemporaryDirectory(prefix="tubeforge-voice-") as tmp:
        src, out = Path(tmp) / "src.wav", Path(tmp) / "out.wav"
        src.write_bytes(take)
        _run(data_dir, {
            "cmd": "convert", "converter": str(converter_dir(data_dir)), "src": str(src),
            "embedding": list(target.values), "shape": list(target.shape), "out": str(out),
        })  # fmt: skip
        return out.read_bytes()


def transcribe(data_dir: Path, wav: bytes, language: str) -> str:
    """What the owner said in the consent recording (local speech-to-text)."""
    if _override is not None:
        return _override.stt(wav, language)
    with tempfile.TemporaryDirectory(prefix="tubeforge-voice-") as tmp:
        path = Path(tmp) / "consent.wav"
        path.write_bytes(wav)
        model = str(models_dir(data_dir) / "whisper-tiny")
        out = json.loads(
            _run(data_dir, {"cmd": "stt", "model_dir": model, "wav": str(path), "language": language})
        )
    return str(out["text"])


def similarity(a: Embedding, b: Embedding) -> float:
    """Cosine similarity of two voice embeddings (1 = the same voice)."""
    dot = sum(x * y for x, y in zip(a.values, b.values, strict=False))
    na = math.sqrt(sum(x * x for x in a.values))
    nb = math.sqrt(sum(y * y for y in b.values))
    return dot / (na * nb) if na and nb else 0.0


DIGIT_WORDS = {
    "zero": "0", "oh": "0", "one": "1", "two": "2", "to": "2", "too": "2", "three": "3", "four": "4",
    "for": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}  # fmt: skip


def spoken_digits(text: str) -> str:
    """The digits in a transcript, in order ("four 7, one" → "471")."""
    out = []
    for token in re.findall(r"[a-zA-Z]+|\d", text.lower()):
        if token.isdigit():
            out.append(token)
        elif token in DIGIT_WORDS:
            out.append(DIGIT_WORDS[token])
    return "".join(out)


def code_matches(transcript: str, code: str) -> bool:
    return code in spoken_digits(transcript)
