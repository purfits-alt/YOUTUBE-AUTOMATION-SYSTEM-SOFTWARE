"""Static checks of the owner's Windows script (it cannot run on Linux CI)."""

from __future__ import annotations

import re
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "infra" / "windows" / "tubeforge.ps1"


def _function(name: str) -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    match = re.search(rf"^function {name} \{{\n(.*?)^\}}", text, re.S | re.M)
    assert match, name
    return match.group(1)


def test_a_failed_web_build_is_reported_not_silent() -> None:
    # Owner report 2026-12-08: "build again and again, it shows the old version".
    body = _function("Build-Dashboard")
    install, build = body.index("install --frozen-lockfile"), body.index("-C $web build")
    checks = [m.start() for m in re.finditer(r"\$LASTEXITCODE -ne 0", body)]
    assert any(install < c < build for c in checks), "install exit code not checked"
    assert any(c > build for c in checks), "build exit code not checked"
    assert body.count("'FAIL'") >= 3 and "OLD pages" in body
    assert "tubeforge-version.txt" in body


def test_status_and_update_say_whether_the_web_pages_are_current() -> None:
    assert "Test-DashboardCurrent" in _function("Invoke-Status")
    update = _function("Invoke-Update")
    assert "Get-DashboardVersion" in update and "still the old version" in update
    assert "Build-Dashboard" in _function("Invoke-Setup")
