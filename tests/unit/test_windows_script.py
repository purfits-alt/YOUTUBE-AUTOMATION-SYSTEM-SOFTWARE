"""Static checks of the owner's Windows script (it cannot run on Linux CI)."""

from __future__ import annotations

import re
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "infra" / "windows" / "tubeforge.ps1"


def _function(name: str) -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    match = re.search(rf"^function {name}(?:\([^)]*\))? \{{\n(.*?)^\}}", text, re.S | re.M)
    assert match, name
    return match.group(1)


def test_a_failed_web_build_is_reported_not_silent() -> None:
    # Owner report 2026-12-08: "build again and again, it shows the old version".
    body = _function("Build-Dashboard")
    install, build = body.index("install --frozen-lockfile"), body.index("@pre build")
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


def test_update_downloads_before_it_stops_tubeforge() -> None:
    # Owner report 2026-12-13: no internet for a moment → update stopped TubeForge and left it off.
    update = _function("Invoke-Update")
    fetch, stop = update.index("fetch origin $Branch"), update.index("Invoke-Stop")
    assert fetch < stop, "TubeForge must keep running until the download worked"
    assert "foreach ($try in 1..3)" in update and "Start-Sleep -Seconds 10" in update
    assert update.count("fetch origin") == 1
    assert "TubeForge was not stopped" in update


def test_the_auditor_role_never_stops_setup() -> None:
    # Phase 11 step D + owner report 2026-12-13: the "postgres" password was lost and the update
    # stopped half way. The role is optional (ADR-0040): Enter skips, a wrong password only warns.
    init = _function("Initialize-Database")
    assert "GRANT tf_auditor TO tubeforge" in init and "Initialize-AuditorRole" not in init
    auditor = _function("Initialize-AuditorRole")
    assert "tf_auditor_ready()" in auditor and "2>" not in auditor  # PowerShell 5.1: stderr would stop
    assert "Connect-PostgresSuperuser $psql -Optional" in auditor and "throw" not in auditor
    assert "GRANT SELECT, INSERT ON audit_reports TO tf_auditor" in auditor
    assert "Remove-Item Env:\\PGPASSWORD" in auditor
    connect = _function("Connect-PostgresSuperuser")
    assert connect.count("$Optional) { return $false }") == 3 and "press Enter to skip" in connect
    setup = _function("Invoke-Setup")
    upgrade = setup.index("tubeforge-db.exe') upgrade")
    assert setup.index("Initialize-Database") < upgrade < setup.index("Initialize-AuditorRole")


def test_functions_that_return_a_value_show_what_their_programs_print() -> None:
    # Owner report 2026-12-19: "benchmark" printed only its first line. In PowerShell a program's
    # output inside a function becomes the function's return value, so the table was never shown.
    bench = _function("Invoke-Benchmark")
    assert "tubeforge-admin.exe') benchmark | Out-Host" in bench and "return $LASTEXITCODE" in bench
    build = _function("Build-Dashboard")
    assert "install --frozen-lockfile | Out-Host" in build and "@pre build | Out-Host" in build


def test_the_database_is_backed_up_before_every_migration() -> None:
    # Owner rule 2026-12-25: back up every database that is changed; nothing is deleted.
    setup = _function("Invoke-Setup")
    assert setup.index("Backup-DatabaseBeforeMigration") < setup.index("tubeforge-db.exe') upgrade")
    body = _function("Backup-DatabaseBeforeMigration")
    assert "pg_dump" in body and "-Fc" in body and "$Paths.Backups" in body
    assert "$LASTEXITCODE -ne 0) { throw" in body  # a failed backup stops before the migration
    assert "Remove-Item" not in body


def test_backup_commands_show_their_output_and_restore_is_safe() -> None:
    # Phase 15 step A (ADR-0054): backup, export-key, restore-test and restore.
    text = SCRIPT.read_text(encoding="utf-8")
    for cmd in ("backup", "export-key", "restore-test", "restore"):
        assert f"'{cmd}'" in text.split("[string]$Command")[0]  # allowed in ValidateSet
    admin = _function("Invoke-Admin")
    assert "@AdminArgs | Out-Host" in admin and "TUBEFORGE_PG_BIN" in admin
    restore = _function("Invoke-Restore")
    order = [
        restore.index(s)
        for s in ("Invoke-Stop", "Invoke-Admin $adminArgs", "tubeforge-db.exe') upgrade", "Invoke-Start")
    ]
    assert order == sorted(order)
    assert "return 1" in restore.split("tubeforge-db.exe')")[0]  # a failed restore does not start TubeForge
    assert "Remove-Item" not in restore and "Remove-Item" not in _function("Invoke-Backup")


def test_restore_test_right_is_optional_and_new_roles_get_it() -> None:
    setup = _function("Invoke-Setup")
    assert setup.index("Initialize-AuditorRole") < setup.index("Initialize-RestoreTestRight")
    right = _function("Initialize-RestoreTestRight")
    assert "-Optional:(-not $Required)" in right and "ALTER ROLE tubeforge CREATEDB" in right
    assert "throw" not in right
    assert "CREATE ROLE tubeforge LOGIN CREATEDB" in _function("Initialize-Database")


def test_allow_restore_test_asks_plainly_and_checks_the_result() -> None:
    # Owner report 2026-12-26: setup's optional question was skipped, so the restore test failed.
    assert "'allow-restore-test'" in SCRIPT.read_text(encoding="utf-8").split("[string]$Command")[0]
    allow = _function("Invoke-AllowRestoreTest")
    assert "-Required" in allow and "return 1" in allow
    right = _function("Initialize-RestoreTestRight")
    assert right.count("SELECT rolcreatedb") == 2  # checked again after ALTER ROLE
    assert "tubeforge.ps1 allow-restore-test" in right


def test_setup_puts_the_new_pc_guide_on_the_install_drive() -> None:
    # Owner request 2026-12-26: "place a folder in local drive D" with the setup guide.
    text = SCRIPT.read_text(encoding="utf-8")
    assert "Guides  = Join-Path $InstallRoot 'Guides'" in text
    setup = _function("Invoke-Setup")
    assert setup.index("Copy-Guides") < setup.index("& uv sync --frozen")
    guide = _function("Copy-Guides")
    assert "throw" not in guide
    # Owner request 2026-12-27: two separate guides; the Admin PC guide only on the Admin PC.
    assert "'TEAM_MEMBER_PC_GUIDE.md' = 'TubeForge - Team member PC guide (C2).txt'" in guide
    # Owner request 2026-12-29: the Tailscale and Team hub steps as their own guide, on every PC.
    shared = guide.split("if ((Get-Edition) -ne 'team') {")[0]
    tailscale = "$guides['TAILSCALE_SETUP_GUIDE.md'] = 'TubeForge - Tailscale and Team hub setup guide.txt'"
    assert tailscale in shared
    admin_only = guide.split("if ((Get-Edition) -ne 'team') {")[1].split("}")[0]
    assert "$guides['ADMIN_PC_GUIDE.md'] = 'TubeForge - Admin PC guide (C1).txt'" in admin_only
    assert "$guides['NEW_ADMIN_PC_GUIDE.md'] = 'TubeForge - New Admin PC guide (C3).txt'" in admin_only
    assert "$guides['TEAM_TEST_T7.md'] = 'TubeForge - Team test (T7).txt'" in admin_only  # Phase 15T T7
    docs = SCRIPT.parents[2] / "docs"
    admin = (docs / "ADMIN_PC_GUIDE.md").read_text(encoding="utf-8")
    for step in (
        "winget install --id astral-sh.uv -e",
        "get-tubeforge.ps1",
        "move-out -Out",
        "TUBEFORGE_RESTORE_PENDING",
        "allow-restore-test",
        "tubeforge.ps1 restore -File",
        "19F3-BF81-300C-2FE0",
        "PC licences",
    ):
        assert step in admin, step
    team = (docs / "TEAM_MEMBER_PC_GUIDE.md").read_text(encoding="utf-8")
    for step in (
        "winget install --id astral-sh.uv -e",
        "setup -Edition team",
        "THIS PC'S CODE",
        "OWN free AI keys",
    ):
        assert step in team, step
    assert "move-out" not in team and "restore -File" not in team  # nothing of the Admin PC
    new_admin = (docs / "NEW_ADMIN_PC_GUIDE.md").read_text(encoding="utf-8")
    for step in (
        "install-new-admin-pc.ps1",
        "THIS PC'S CODE",
        "Paste the Admin licence",
        "$env:TUBEFORGE_NEW_ADMIN = '1'",
        "Only the owner makes Admin licences",
        "Settings > Name and logo",
    ):
        assert step in new_admin, step
    assert "Settings & Integrations > Admin licences" in admin  # PART E on the owner's PC


def test_db_local_only_checks_first_and_says_to_restart() -> None:
    # Phase 15 step B: doctor reports where the database listens; one command limits it to this PC.
    text = SCRIPT.read_text(encoding="utf-8")
    assert "'db-local-only' { exit (Invoke-DbLocalOnly) }" in text
    assert "Test-DatabaseLocalOnly $psql | Out-Null" in _function("Invoke-Doctor")
    check = _function("Test-DatabaseLocalOnly")  # a failed login before setup must not stop doctor
    assert check.index("$ErrorActionPreference = 'Continue'") < check.index("SHOW listen_addresses")
    fix = _function("Invoke-DbLocalOnly")
    assert fix.index("Test-DatabaseLocalOnly") < fix.index("Connect-PostgresSuperuser")
    assert "ALTER SYSTEM SET listen_addresses = '127.0.0.1'" in fix and "restart the PC" in fix
    assert "Remove-Item Env:\\PGPASSWORD" in fix


def test_install_voice_clone_is_one_command() -> None:
    # Owner report 2026-12-26: the clone tools were only offered during setup; now one command adds them.
    text = SCRIPT.read_text(encoding="utf-8")
    assert "'install-voice-clone' { exit (Invoke-InstallVoiceClone) }" in text
    assert "'install-voice-clone'" in text.split("[string]$Command")[0]  # allowed in ValidateSet
    body = _function("Invoke-InstallVoiceClone")
    assert "fetch-voices --clone | Out-Host" in body and "Record the consent again" in body


def test_setup_asks_for_the_owner_password_friendlier() -> None:
    # Gap G5 (Phase 1): the hidden prompt with no echo was awkward and paste unreliable.
    ask = _function("Read-OwnerPassword")
    assert "-AsSecureString" in ask and "star" in ask and "Ctrl+V" in ask
    assert "check-password" in ask and "not accepted" in ask and "-ceq $first" in ask
    for name in ("Initialize-Owner", "Invoke-ResetPassword"):
        body = _function(name)
        assert "Read-OwnerPassword" in body
        assert "finally { Remove-Item Env:\\TUBEFORGE_OWNER_PASSWORD" in body  # never left behind


def test_restore_runs_unattended_only_when_asked() -> None:
    # Phase 15 step D: the clean-install CI job restores without anyone typing YES.
    restore = _function("Invoke-Restore")
    assert "if ($NonInteractive) { $adminArgs += '--yes' }" in restore


def test_the_web_build_runs_inside_the_web_folder() -> None:
    # Phase 15 step D (clean-install CI): with only Node.js, corepack started from the app folder took
    # the newest pnpm, which the web project refuses. Started in apps\web it reads packageManager.
    body = _function("Build-Dashboard")
    assert body.index("Push-Location -LiteralPath $web") < body.index("install --frozen-lockfile")
    assert "-C $web" not in body and "finally { Pop-Location }" in body


def test_repair_db_brings_the_database_back_and_start_and_setup_use_it() -> None:
    # Owner report 2026-12-26: "The TubeForge backend is not responding" - the page loads, the database
    # does not answer on 127.0.0.1 (service stopped after a restart, or listening on ::1 only).
    text = SCRIPT.read_text(encoding="utf-8")
    assert (
        "'repair-db' { exit (Invoke-RepairDb) }" in text
        and "'repair-db'" in text.split("[string]$Command")[0]
    )
    body = _function("Invoke-RepairDb")
    assert "Start-Service" in body and "Test-DatabasePort '::1'" in body
    assert "ALTER SYSTEM SET listen_addresses = '127.0.0.1'" in body and "Restart-Service" in body
    assert "Invoke-RepairDb" in _function("Invoke-Start") and "Invoke-RepairDb" in _function("Invoke-Setup")
    assert "repair-db" in _function("Invoke-Status") and "repair-db" in _function("Invoke-Doctor")
    # db-local-only names the address itself: 'localhost' can mean ::1 only on Windows.
    local_only = _function("Invoke-DbLocalOnly")
    assert "listen_addresses = '127.0.0.1'" in local_only
    assert "listen_addresses = 'localhost'" not in local_only


def test_the_heavy_worker_runs_below_normal_priority() -> None:
    # Phase 15 step E: renders must not make the owner's 8 GB PC sluggish.
    body = _function("Invoke-Start")
    assert "if ($p.Name -eq 'worker-heavy')" in body and "ProcessPriorityClass]::BelowNormal" in body


def test_setup_can_make_a_worker_pc_and_prints_its_code() -> None:
    """Phase 15T T2 (ADR-0055): -Edition team is kept in the config; a worker PC gets no Admin account."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert "[ValidateSet('', 'admin', 'team')]" in text and "'pc-code'" in text.split("[string]$Command")[0]
    assert "'pc-code' { exit (Invoke-PcCode) }" in text
    assert 'edition = "{0}"' in text and "function Get-Edition" in text and "function Set-Edition" in text
    setup = text.split("function Invoke-Setup")[1].split("\nfunction ")[0]
    team, admin = setup.split("if ((Get-Edition) -eq 'team') {")[1].split("} else {", 1)
    assert "pc-code" in team and "Initialize-Owner" not in team
    assert "init-admin-key" in admin.split("Initialize-Owner")[0]


def test_the_team_hub_is_tailscale_only_and_optional() -> None:
    """T4 (ADR-0055): the firewall rule lets in Tailscale only, on port 8766; the dashboard stays local."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert "'install-tailscale', 'hub-firewall', 'video-report', 'agent-report')]" in text
    assert "winget.exe install --id Tailscale.Tailscale -e" in text and "[Y/N]" in text
    rule = text.split("function Invoke-HubFirewall")[1].split("\nfunction ")[0]
    assert "-InterfaceAlias 'Tailscale'" in rule and "100.64.0.0/10" in rule and "fd7a:115c:a1e0::/48" in rule
    assert "-LocalPort $HubPort" in rule and "8765" not in rule.split("-LocalPort")[1]
    assert "$HubPort = 8766" in text
    assert "Name = 'hub';          Exe = 'tubeforge-hub.exe'" in text and "Optional = $true" in text
    start = text.split("function Invoke-Start")[1].split("\nfunction ")[0]
    assert "(Get-Edition) -ne 'admin') { continue }" in start  # a team PC never runs the hub


def test_the_password_check_never_passes_an_empty_name() -> None:
    # Owner report 2026-12-31: reset-password passed --name '' and Windows PowerShell dropped the empty
    # value, so the checker refused every password ("argument --name: expected one argument").
    read = _function("Read-OwnerPassword")
    assert "--name $Name)" not in read
    assert "if ($Name) { $checkArgs += @('--name', $Name) }" in read
    assert "& $admin @checkArgs" in read


def test_setup_joins_the_runbooks_into_one_guide_on_the_admin_pc() -> None:
    # Phase 16: docs/runbooks (README, then 01-07) as one plain-text file in the Guides folder.
    guide = _function("Copy-Guides")
    runbooks = guide.split("$runbooks = ")[1]
    assert "(Get-Edition) -ne 'team'" in runbooks
    assert "'TubeForge - What to do when something goes wrong.txt'" in runbooks
    assert "Sort-Object Name" in runbooks


def test_status_ends_with_what_needs_you_and_changes_nothing() -> None:
    # Owner request 2027-01-01: status suggests what to do next, read from TubeForge's own data.
    assert "Show-NextSteps" in _function("Invoke-Status")
    steps = _function("Show-NextSteps")
    assert "'What needs you'" in steps
    assert "& $admin next-steps" in steps
    assert "repair-db" in steps  # no database: say how to start it instead of failing
    # Owner 2027-01-02: a line on stderr stopped status silently after the heading under 'Stop'.
    assert "$ErrorActionPreference = 'Continue'" in steps and "2>&1" in steps and "2>$null" not in steps
    assert "could not read the list: $why" in steps
    for verb in ("Stop-", "Remove-", "Set-Content", " restore", " backup"):
        assert verb not in steps, verb


def test_video_report_is_read_only_and_passes_the_title() -> None:
    """Owner report 2027-01-02: one video's stage, renders and jobs, to paste when it is stuck."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert "'video-report' { exit (Invoke-VideoReport) }" in text and "[string]$Title = ''" in text
    body = text.split("function Invoke-VideoReport")[1].split("\nfunction ")[0]
    # Owner report 2027-01-02: both printed nothing (the output became the function's return value).
    assert "Invoke-Admin @('video-report', '--title', $Title)" in body
    assert "'agent-report' { exit (Invoke-AgentReport) }" in text
    assert (
        "Invoke-Admin @('agent-report')"
        in text.split("function Invoke-AgentReport")[1].split("\nfunction ")[0]
    )
    assert "| Out-Host" in text.split("function Invoke-Admin")[1].split("\nfunction ")[0]


def test_console_lines_are_plain_ascii() -> None:
    """Owner's status 2027-01-02 showed "├ù" for "×" and "ΓÇ£" for "“" in the Windows console."""
    from tubeforge.admin import _console

    line = _console("8 × a voice-over for “RAG” · stage — Settings › Backups")
    assert line == '8 x a voice-over for "RAG" - stage - Settings > Backups' and line.isascii()
    assert _console("Idea → video 🎬") == "Idea ? video ?"  # any other letter can never fail to print
