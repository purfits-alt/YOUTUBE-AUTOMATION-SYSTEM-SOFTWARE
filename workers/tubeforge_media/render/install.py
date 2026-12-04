"""``tubeforge-admin fetch-ffmpeg``: install FFmpeg for rendering (one time, safe to re-run, ADR-0038).

On Windows a pinned FFmpeg build (7.1.1 "essentials", ≈ 92 MB) is downloaded from its GitHub
release, checked by size **and** sha256, and only ``ffmpeg.exe``, ``ffprobe.exe`` and the licence
are kept in ``<data>/tools/ffmpeg``. FFmpeg runs as a separate program; TubeForge never links it.
On Linux and macOS FFmpeg comes from the system's package manager (``apt install ffmpeg``).
"""

from __future__ import annotations

import shutil
import sys
import zipfile
from pathlib import Path

import httpx

from tubeforge_media.render.tools import find, local_dir
from tubeforge_media.tts.install import _check_host, fetch_file
from tubeforge_media.tts.registry import ModelFile

WINDOWS_BUILD = ModelFile(
    name="ffmpeg-7.1.1-essentials_build.zip",
    url="https://github.com/GyanD/codexffmpeg/releases/download/7.1.1/ffmpeg-7.1.1-essentials_build.zip",
    size=92234348,
    sha256="04861d3339c5ebe38b56c19a15cf2c0cc97f5de4fa8910e4d47e5e6404e4a2d4",
)
KEEP = {"bin/ffmpeg.exe": "ffmpeg.exe", "bin/ffprobe.exe": "ffprobe.exe", "LICENSE": "LICENSE.txt"}


def unpack(archive: Path, dest: Path) -> list[Path]:
    """Copy only the two programs and the licence out of the build (no paths from the archive)."""
    out: list[Path] = []
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            inner = info.filename.split("/", 1)[-1]
            if inner in KEEP:
                target = dest / KEEP[inner]
                part = target.with_suffix(target.suffix + ".part")
                with z.open(info) as src, part.open("wb") as fh:
                    shutil.copyfileobj(src, fh, 1 << 20)
                part.replace(target)
                out.append(target)
    if len(out) != len(KEEP):
        raise ValueError("The FFmpeg download is incomplete.")
    return out


def fetch_ffmpeg(data_dir: Path, *, platform: str = sys.platform) -> str:
    """Install FFmpeg if needed; returns where it is."""
    dest = local_dir(data_dir)
    if platform != "win32":
        found = find()
        if found is None:
            raise ValueError(
                "FFmpeg is not installed. Install it with your package manager (apt install ffmpeg)."
            )
        return found.ffmpeg
    if (dest / "ffmpeg.exe").is_file() and (dest / "ffprobe.exe").is_file():
        return str(dest / "ffmpeg.exe")
    downloads = data_dir / "tools" / "downloads"
    with httpx.Client(timeout=120, follow_redirects=True, event_hooks={"request": [_check_host]}) as http:
        fetch_file(http, WINDOWS_BUILD, downloads)
    unpack(downloads / WINDOWS_BUILD.name, dest)
    (downloads / WINDOWS_BUILD.name).unlink(missing_ok=True)
    return str(dest / "ffmpeg.exe")
