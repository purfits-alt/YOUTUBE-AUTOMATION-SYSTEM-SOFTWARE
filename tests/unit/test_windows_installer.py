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


def test_new_people_get_a_team_member_pc_and_only_the_owner_moves_an_admin_pc() -> None:
    """Owner decisions 2026-12-27 (ADR-0055, D-18): a team PC, moving the owner's Admin PC, or a new
    Admin PC that opens with the owner's Admin licence. Never a brand-new Admin PC of its own."""
    menu = INSTALLER.split("$pick = Read-Choice 'Which PC is this?'")[1].split("$script:Installing")[0]
    assert "TEAM MEMBER PC" in menu and "ADMIN PC (the owner only), moving from my OLD PC" in menu
    assert "NEW ADMIN PC (white label or a second business) - opens with an Admin licence" in menu
    assert "brand-new" not in menu  # a brand-new Admin PC of its own is not offered
    assert "$Role = @('team', 'admin', 'newadmin')[$pick - 1]" in menu
    assert "$Mode = @('new', 'move', 'new')[$pick - 1]" in menu
    assert "if ($Role -eq 'newadmin') { $env:TUBEFORGE_NEW_ADMIN = '1' }" in INSTALLER
    assert "Env:\\TUBEFORGE_NEW_ADMIN" in INSTALLER  # cleared again after setup
    assert "if ($Role -eq 'team') { $setupArgs['Edition'] = 'team' }" in INSTALLER
    team = INSTALLER.split("if ($Role -eq 'team') {\n    Write-Host 'This is a TEAM MEMBER PC.")[1][:600]
    assert "PC''S CODE" in INSTALLER and "licence" in team and "OWN free AI keys" in team


def test_setup_refuses_an_admin_pc_without_the_owners_key() -> None:
    manager = (WINDOWS / "tubeforge.ps1").read_text(encoding="utf-8")
    assert "this PC cannot become an Admin PC" in manager
    # A new Admin PC (D-18): no account at setup; it is made with the owner's Admin licence.
    owner = manager.split("function Initialize-Owner {")[1].split("\nfunction ")[0]
    assert owner.index("TUBEFORGE_NEW_ADMIN") < owner.index("create-owner")


def test_the_installer_says_which_pc_it_installs_at_every_step() -> None:
    # Owner request 2026-12-26: keep it mentioned (Admin new / Admin moving from the old backup PC / team).
    assert "ValidateSet" not in INSTALLER  # Windows PowerShell 5.1 refused ValidateSet('') (CI)
    for text in ("ADMIN PC, brand-new", "ADMIN PC (owner), moving from the OLD backup PC", "TEAM MEMBER PC"):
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


def test_the_admin_pc_and_team_pcs_have_separate_installers() -> None:
    """Owner request 2026-12-27: separate installers and downloads for C1, C2 and (D-18) C3."""
    admin = (WINDOWS / "install-admin-pc.ps1").read_text(encoding="utf-8")
    team = (WINDOWS / "install-team-pc.ps1").read_text(encoding="utf-8")
    new_admin = (WINDOWS / "install-new-admin-pc.ps1").read_text(encoding="utf-8")
    assert "Role = 'newadmin'; Mode = 'new'" in new_admin and "MoveFrom" not in new_admin
    assert "& $main @named" in new_admin and all(ord(c) < 128 for c in new_admin)
    assert "Role = 'admin'; Mode = 'move'" in admin and "$named['MoveFrom']" in admin
    assert "Role = 'team'; Mode = 'new'" in team and "MoveFrom" not in team and "'admin'" not in team
    for text in (admin, team):
        assert "& $main @named" in text and "exit $LASTEXITCODE" in text
        assert "infra/windows/install-tubeforge.ps1" in text  # always the newest main installer
        assert all(ord(c) < 128 for c in text)
    docs = WINDOWS.parents[1] / "docs"
    assert "install-admin-pc.ps1" in (docs / "ADMIN_PC_GUIDE.md").read_text(encoding="utf-8")
    guide = (docs / "TEAM_MEMBER_PC_GUIDE.md").read_text(encoding="utf-8")
    assert "install-team-pc.ps1" in guide and "install-admin-pc.ps1" not in guide
