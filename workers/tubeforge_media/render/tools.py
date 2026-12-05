"""FFmpeg discovery and execution, free RAM, and the night render window.

FFmpeg always runs from an argument list (never a shell): the install path has spaces. Filter graphs
go through a script file, so a long video never hits the Windows command-line limit.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from functools import cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


class RenderError(Exception):
    """FFmpeg failed or is missing; the message is safe to show the owner."""


@dataclass(frozen=True)
class Ffmpeg:
    ffmpeg: str
    ffprobe: str
    major: int


def _version(exe: str) -> int:
    try:
        out = subprocess.run(  # noqa: S603 - argv list, no shell
            [exe, "-version"], capture_output=True, text=True, timeout=20, check=False
        ).stdout
    except OSError:
        return 0
    m = re.search(r"version n?(\d+)", out)
    return int(m.group(1)) if m else 0


def local_dir(data_dir: Path) -> Path:
    """Where ``tubeforge-admin fetch-ffmpeg`` puts FFmpeg (Windows)."""
    return data_dir / "tools" / "ffmpeg"


def _installed() -> str | None:
    from tubeforge.config import get_settings

    try:
        exe = local_dir(get_settings().resolved_data_dir) / (
            "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
        )
    except Exception:  # settings not available (unit tests without a config)
        return None
    return str(exe) if exe.is_file() else None


@cache
def find() -> Ffmpeg | None:
    """``TUBEFORGE_FFMPEG``, else the copy installed by fetch-ffmpeg, else FFmpeg on the PATH."""
    exe = os.environ.get("TUBEFORGE_FFMPEG") or _installed() or shutil.which("ffmpeg")
    if not exe or not Path(exe).exists():
        return None
    probe = str(Path(exe).with_name("ffprobe" + (".exe" if exe.lower().endswith(".exe") else "")))
    if not Path(probe).exists():
        probe = shutil.which("ffprobe") or ""
    if not probe:
        return None
    return Ffmpeg(exe, probe, _version(exe))


def require() -> Ffmpeg:
    tools = find()
    if tools is None:
        raise RenderError(
            "FFmpeg is not installed. On Windows run tubeforge.ps1 setup (it installs FFmpeg), then retry."
        )
    return tools


def script_args(tools: Ffmpeg, graph_file: Path) -> list[str]:
    """Read the filter graph from a file.

    ``-filter_complex_script`` works on every FFmpeg up to 7.x (only deprecated in 7); the pinned
    Windows build is 7.1.1. The ``-/filter_complex`` file syntax is used only from FFmpeg 8 on: on
    7.1.1 every scene render produced no picture with it (CI, Windows, 2026-12-05)."""
    return (
        ["-/filter_complex", str(graph_file)]
        if tools.major >= 8
        else ["-filter_complex_script", str(graph_file)]
    )


Runner = Callable[[Sequence[str]], str]


def run(argv: Sequence[str], *, timeout_s: float = 6 * 3600) -> str:
    """Run FFmpeg and return its log (stderr). Raises RenderError with the last useful lines."""
    try:
        proc = subprocess.run(  # noqa: S603 - argv list, no shell
            list(argv),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        raise RenderError(f"FFmpeg took longer than {timeout_s / 3600:.0f} h and was stopped.") from exc
    except OSError as exc:
        raise RenderError(f"FFmpeg could not start: {exc}") from exc
    if proc.returncode != 0:
        tail = " | ".join(line for line in proc.stderr.strip().splitlines()[-10:] if line.strip())
        raise RenderError(f"FFmpeg stopped with code {proc.returncode}: {tail[-1200:]}")
    return proc.stderr


def probe_duration(tools: Ffmpeg, path: Path) -> float:
    out = subprocess.run(  # noqa: S603 - argv list, no shell
        [
            tools.ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    ).stdout.strip()
    try:
        return float(out)
    except ValueError as exc:
        raise RenderError(f"ffprobe could not read {path.name}.") from exc


def probe(tools: Ffmpeg, path: Path) -> dict[str, Any]:
    """ffprobe's view of a file (format and streams)."""
    proc = subprocess.run(  # noqa: S603 - argv list, no shell
        [tools.ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    try:
        data = json.loads(proc.stdout or "{}")
    except ValueError as exc:
        raise RenderError(f"ffprobe could not read {path.name}.") from exc
    return data if isinstance(data, dict) else {}


# ------------------------------------------------------------------------------------------ RAM
class _MemStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def available_mb() -> int | None:
    """Free physical RAM in MB (Windows and Linux); None when it cannot be read."""
    if sys.platform == "win32":
        stat = _MemStatus()
        stat.dwLength = ctypes.sizeof(_MemStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
            return int(stat.ullAvailPhys // (1024 * 1024))
        return None
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except OSError:
        return None
    return None


# ----------------------------------------------------------------------------------- night window
def in_window(now: datetime, start: time, end: time, tz: str) -> bool:
    local = now.astimezone(ZoneInfo(tz)).time()
    if start <= end:
        return start <= local < end
    return local >= start or local < end  # crosses midnight (default 01:00–07:00 does not)


def next_window_start(now: datetime, start: time, tz: str) -> datetime:
    zone = ZoneInfo(tz)
    local = now.astimezone(zone)
    at = local.replace(hour=start.hour, minute=start.minute, second=0, microsecond=0)
    if at <= local:
        at += timedelta(days=1)
    return at
