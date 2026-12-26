"""Static checks of the one-click installer (owner request 2026-12-26). It runs for real in the
"Windows - clean install" CI job; these checks guard the promises made to the owner."""

from __future__ import annotations

import re
from pathlib import Path

WINDOWS = Path(__file__).resolve().parents[2] / "infra" / "windows"
INSTALLER = (WINDOWS / "install-tubeforge.ps1").read_text(encoding="utf-8")


def _function(name: str, text: str = INSTALLER) -> str:
    match = re.search(rf"^function {name}(?:\([^)]*\))? \{{\n(.*?)^\}}", text, re.S | re.M)
    assert match, name
    return match.group(1)


def test_the_installer_is_plain_ascii_for_windows_powershell() -> None:
    INSTALLER.encode("ascii")  # Windows PowerShell 5.1 misreads other characters in a file without BOM


def test_every_program_is_asked_for_before_it_is_installed() -> None:
    for name in ("Install-Program", "Install-Postgres"):
        body = _function(name)
        assert body.index("Confirm-Step") < body.index("& winget install"), name
        assert "Stop-Installer" in body  # a "no" stops cleanly, nothing else changed
    for program in ("Git.Git", "astral-sh.uv", "OpenJS.NodeJS.LTS"):
        assert f"'{program}'" in INSTALLER
    # Only Y counts as yes; the unattended switches are for CI.
    assert "'^[yY]'" in _function("Confirm-Step") and "$Yes -or $NonInteractive" in _function("Confirm-Step")


def test_the_postgres_password_never_goes_on_a_command_line_or_into_a_file() -> None:
    body = _function("Install-Postgres")
    assert "--interactive" in body and "superpassword" not in INSTALLER
    assert "-AsSecureString" in _function("Read-PostgresPassword")
    finally_block = INSTALLER[INSTALLER.rindex("} finally {") :]
    assert "TUBEFORGE_PG_SUPERUSER_PASSWORD" in finally_block and "PGPASSWORD" in finally_block


def test_a_team_member_pc_installs_nothing_until_the_team_edition() -> None:
    team = INSTALLER.index("if ($Role -eq 'team')")
    assert INSTALLER.index("exit 0", team) < INSTALLER.index("Install-Program 'Git'")
    assert "Phase 15T" in INSTALLER[team : team + 600]


def test_the_installer_says_which_pc_it_installs_at_every_step() -> None:
    # Owner request 2026-12-26: keep it mentioned (Admin new / Admin moving from the old backup PC / team).
    assert "ValidateSet" not in INSTALLER  # Windows PowerShell 5.1 refused ValidateSet('') (CI)
    for text in ("ADMIN PC, brand-new", "ADMIN PC, moving from my OLD (backup) PC", "TEAM MEMBER PC"):
        assert text in INSTALLER
    for role in ("Editor", "Author", "Subscriber/Worker"):
        assert role in INSTALLER
    assert "Installing: $script:Installing" in _function("Write-Step")
    assert 'Write-Host "Installed: $script:Installing"' in INSTALLER


def test_moving_restores_the_backup_key_file_and_media_and_makes_no_throwaway_account() -> None:
    assert "TUBEFORGE_RESTORE_PENDING = '1'" in INSTALLER
    assert "'restore' @{ File = $move.Dump; KeyFile = $move.Key }" in INSTALLER
    assert "& $Manager $Command @named" in INSTALLER  # named settings (PowerShell 5.1)
    assert "& robocopy $move.Media" in INSTALLER
    owner = _function("Initialize-Owner", (WINDOWS / "tubeforge.ps1").read_text(encoding="utf-8"))
    assert owner.index("TUBEFORGE_RESTORE_PENDING") < owner.index("create-owner")


def test_the_old_pc_fills_the_move_folder_in_one_command() -> None:
    manager = (WINDOWS / "tubeforge.ps1").read_text(encoding="utf-8")
    assert "'move-out'" in manager and "Invoke-Admin @('move-out', '--out', $Out)" in manager
