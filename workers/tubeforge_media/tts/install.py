"""``tubeforge-admin fetch-voices``: install the free TTS engines and voices (one time, safe to re-run).

1. A separate Python environment in ``<data>/tools/tts/venv`` with the pinned engine packages
   (``kokoro-onnx``, ``piper-tts``, from PyPI). TubeForge's own environment never gets them.
2. The model files from the registry, each checked by size **and** sha256 before it is kept
   (Kokoro ≈ 120 MB, each Piper voice ≈ 63 MB). Downloads only from Hugging Face and GitHub.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

import httpx

from tubeforge_media.tts.engines import models_dir, python_bin, tools_dir
from tubeforge_media.tts.registry import ModelFile, Voice, clone_engine, engines, files_for, voices

ALLOWED_DOWNLOAD_SUFFIXES = ("huggingface.co", "hf.co", "github.com", "githubusercontent.com")


def _check_host(request: httpx.Request) -> None:
    host = request.url.host.lower()
    if request.url.scheme != "https" or not any(
        host == s or host.endswith("." + s) for s in ALLOWED_DOWNLOAD_SUFFIXES
    ):
        raise ValueError(f"Refusing to download a voice from {request.url.scheme}://{host}.")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_file(http: httpx.Client, f: ModelFile, dest: Path) -> bool:
    """Download one file unless it is already right; True if downloaded."""
    target = dest / f.name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_size == f.size and _sha256(target) == f.sha256:
        return False
    part = target.with_suffix(target.suffix + ".part")
    digest = hashlib.sha256()
    with http.stream("GET", f.url) as resp, part.open("wb") as fh:
        resp.raise_for_status()
        for chunk in resp.iter_bytes(1 << 20):
            digest.update(chunk)
            fh.write(chunk)
    if part.stat().st_size != f.size or digest.hexdigest() != f.sha256:
        part.unlink(missing_ok=True)
        raise ValueError(f"{f.name}: the download does not match the expected size or checksum.")
    part.replace(target)
    return True


def make_environment(data_dir: Path, *, clone: bool = False) -> Path:
    """Create the TTS environment and install the pinned engines (skipped if already there). With
    ``clone``: also the own-voice clone (OpenVoice V2 converter pinned to a commit, installed without its
    old pinned dependencies; torch CPU, librosa, faster-whisper)."""
    python = python_bin(data_dir)
    venv = tools_dir(data_dir) / "venv"
    if not python.is_file():
        tools_dir(data_dir).mkdir(parents=True, exist_ok=True)
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)  # noqa: S603
    packages = sorted({e.package for e in engines().values()})
    subprocess.run(  # noqa: S603 - fixed, pinned package names
        [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--quiet", *packages], check=True
    )
    if clone:
        pip = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--quiet"]
        subprocess.run([*pip, *clone_engine().packages], check=True)  # noqa: S603 - pinned names
        subprocess.run([*pip, "--no-deps", *clone_engine().no_deps_packages], check=True)  # noqa: S603
    return venv


def chosen(only: Iterable[str] = ()) -> list[Voice]:
    """Voices to install: all, or those whose id or language is listed (``--only en,de``)."""
    wanted = {w.strip() for w in only if w.strip()}
    return [v for v in voices().values() if not wanted or v.id in wanted or v.language in wanted]


def fetch_voices(
    data_dir: Path,
    *,
    only: Iterable[str] = (),
    client: httpx.Client | None = None,
    environment: bool = True,
    clone: bool = False,
) -> list[str]:
    """Install the engines and the chosen voices' files (and, with ``clone``, the own-voice clone);
    returns the names downloaded."""
    if environment:
        make_environment(data_dir, clone=clone)
    dest = models_dir(data_dir)
    dest.mkdir(parents=True, exist_ok=True)
    files: dict[str, ModelFile] = {}
    for voice in chosen(only):
        for f in files_for(voice):
            files[f.name] = f
    if clone:
        for f in clone_engine().files:
            files[f.name] = f
    own = client is None
    http = client or httpx.Client(
        timeout=httpx.Timeout(120.0, connect=15.0),
        follow_redirects=True,
        event_hooks={"request": [_check_host]},
    )
    done: list[str] = []
    try:
        for f in files.values():
            if fetch_file(http, f, dest):
                done.append(f.name)
    finally:
        if own:
            http.close()
    return done
