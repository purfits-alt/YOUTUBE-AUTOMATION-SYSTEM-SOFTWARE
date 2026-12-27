"""This PC's code for a licence (ADR-0055, Phase 15T step T2).

The code is a hash of three things a copy of the TubeForge folder does not carry to another PC:

- Windows: the MachineGuid (registry), the system disk's serial number and the CPU ID.
- Linux (dev/CI): ``/etc/machine-id`` and the board's product UUID when readable.

Only the hash leaves this module, never the raw serial numbers. ``TUBEFORGE_MACHINE_ID`` replaces it
for tests; it is refused when ``env = "prod"``.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

ENV_OVERRIDE = "TUBEFORGE_MACHINE_ID"
_CODE = re.compile(r"^[A-Z2-7]{20}$")
# One PowerShell call (argv list, no shell): CPU ID and the serial of the disk holding Windows.
_PS_QUERY = (
    "$ErrorActionPreference='Stop';"
    "$c=(Get-CimInstance Win32_Processor | Select-Object -First 1).ProcessorId;"
    "$d=(Get-Partition -DriveLetter $env:SystemDrive.Substring(0,1) | Get-Disk).SerialNumber;"
    "Write-Output ('cpu=' + $c); Write-Output ('disk=' + $d)"
)


class MachineIdError(Exception):
    """This PC's code could not be worked out (the message says why, in plain words)."""


def normalise(code: str) -> str:
    """'abcde-fghij …' → 'ABCDEFGHIJ…' (people copy the code with dashes and spaces)."""
    return re.sub(r"[\s-]", "", code).upper()


def is_code(code: str) -> bool:
    return bool(_CODE.match(normalise(code)))


def pretty(code: str) -> str:
    """ABCDE-FGHIJ-KLMNO-PQRST: easy to read out and compare."""
    raw = normalise(code)
    return "-".join(raw[i : i + 5] for i in range(0, len(raw), 5))


def code_from_parts(parts: list[str]) -> str:
    digest = hashlib.sha256("|".join(["tubeforge-pc-v1", *parts]).encode("utf-8")).digest()
    return pretty(base64.b32encode(digest).decode("ascii")[:20])


def _windows_parts() -> list[str]:  # pragma: no cover - Windows only (CI's Windows jobs run it)
    if sys.platform != "win32":
        raise MachineIdError("not Windows")
    import winreg

    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
        guid = str(winreg.QueryValueEx(key, "MachineGuid")[0]).strip().lower()
    shell = (
        Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    found: dict[str, str] = {}
    last = ""
    for _ in range(3):  # CIM can be slow just after start; ask again before giving up
        try:
            out = subprocess.run(  # noqa: S603 - fixed argv, no input from outside
                [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _PS_QUERY],
                capture_output=True, text=True, timeout=60, check=True,
            ).stdout  # fmt: skip
        except (OSError, subprocess.SubprocessError) as exc:
            last = type(exc).__name__
            continue
        found = dict(line.strip().split("=", 1) for line in out.splitlines() if "=" in line)
        if found.get("cpu") and found.get("disk"):
            break
    if not (guid and found.get("cpu") and found.get("disk")):
        raise MachineIdError(f"Windows did not give the CPU and disk details ({last or 'empty answer'})")
    return [guid, found["cpu"].strip().upper(), found["disk"].strip().upper()]


def _linux_parts() -> list[str]:
    parts = []
    for name in ("/etc/machine-id", "/var/lib/dbus/machine-id", "/sys/class/dmi/id/product_uuid"):
        try:
            value = Path(name).read_text(encoding="ascii").strip().lower()
        except OSError:
            continue
        if value and value not in parts:
            parts.append(value)
    if not parts:
        raise MachineIdError("this PC has no machine id (/etc/machine-id)")
    return parts


@lru_cache(maxsize=1)
def this_pc(env: str = "dev") -> str:
    """This PC's code, ABCDE-FGHIJ-KLMNO-PQRST. Worked out once per process."""
    override = os.environ.get(ENV_OVERRIDE, "").strip()
    if override:
        if env == "prod":
            raise MachineIdError(f"{ENV_OVERRIDE} is for tests only")
        return code_from_parts([override])
    return code_from_parts(_windows_parts() if sys.platform == "win32" else _linux_parts())
