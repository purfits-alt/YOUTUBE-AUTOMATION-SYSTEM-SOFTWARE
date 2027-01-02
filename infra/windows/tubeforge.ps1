<#
.SYNOPSIS
  TubeForge management script for Windows (PowerShell 5.1+).

.DESCRIPTION
  Commands:
    doctor  - check this PC (Windows build, RAM, free disk, tools, folders)
    setup   - create the folder layout, config, Python environment, database and web build
    start   - start the API and both workers, then open the dashboard
    stop    - stop the API and workers
    status  - show running processes, readiness and the installed version
    update  - stop, download the newest version, run setup, start again (one step; needs git)
    reset-password - set a new owner password (if you forgot it); signs out all sessions
    benchmark - time a 2-minute sample render, the quality check and a voice on this PC
    backup  - back up the database now into the backup folder (Settings › Backups; daily at 03:00 too)
    export-key [-Out E:\tubeforge.tfkey] - save the master key, locked with a passphrase, for a USB stick
    restore-test [-File <dump>] [-KeyFile <key file>] - restore a backup into a test database and check it
    allow-restore-test - once: let TubeForge make its restore-test database (asks the "postgres" password)
    db-local-only      - once: the database answers only this PC (asks the "postgres" password; restart the PC after)
    install-voice-clone - install your own-voice clone tools (about 1.5 GB; needed to check your consent)
    restore -File <dump> [-KeyFile <key file>] - replace the database with a backup (saves the current one first)
    repair-db - the dashboard says "backend is not responding": start the database / make it answer 127.0.0.1 again
    move-out -Out <folder> - moving to a new PC: a tested backup, the key file and your media into one folder (USB stick)
    pc-code - this PC's code: a worker sends it to the Admin for a licence (Team edition, ADR-0055)
    install-tailscale - install Tailscale (free) so team member PCs can reach this PC privately (asks Y/N; T4)
    hub-firewall - once, on the Admin PC: let in only Tailscale, port 8766, for the Team hub (asks to allow)

  Editions (ADR-0055): setup -Edition admin (the default; the owner's PC) or setup -Edition team (a worker PC:
  no Admin account; it opens only with a licence for this PC, pasted in the dashboard). The choice is kept in
  config\tubeforge.toml, so update keeps it.

  Install root (owner decision C3): D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE
  The program lives in <root>\app (this repository). Data, models, database and backups
  live next to it. The path contains spaces, so every path below is quoted.

.EXAMPLE
  & "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows\tubeforge.ps1" doctor
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('doctor', 'setup', 'start', 'stop', 'status', 'update', 'reset-password', 'benchmark',
        'backup', 'export-key', 'restore-test', 'restore', 'allow-restore-test', 'db-local-only',
        'install-voice-clone', 'move-out', 'repair-db', 'pc-code', 'install-tailscale', 'hub-firewall', 'video-report', 'agent-report')]
    [string]$Command = 'status',

    # backup / restore (Phase 15 step A, ADR-0054): the .dump file, the key file, where to save a key file.
    [string]$File = '',
    [string]$KeyFile = '',
    [string]$Out = '',

    # video-report: part of the video's title (owner report 2027-01-02).
    [string]$Title = '',

    [string]$InstallRoot = '',

    # setup: admin = the owner's PC (default), team = a worker PC opened by a licence (ADR-0055).
    [ValidateSet('', 'admin', 'team')]
    [string]$Edition = '',

    [int]$Port = 8765,

    # update: the branch to follow (the owner's PC follows main).
    [string]$Branch = 'main',

    # CI / unattended mode: never prompt; read the PostgreSQL superuser password from
    # the TUBEFORGE_PG_SUPERUSER_PASSWORD environment variable.
    [switch]$NonInteractive,

    [switch]$NoBrowser
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# ---------------------------------------------------------------- paths
$AppDir = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
if (-not $InstallRoot) {
    if ($env:TUBEFORGE_HOME) {
        $InstallRoot = $env:TUBEFORGE_HOME
    } elseif ((Split-Path $AppDir -Leaf) -eq 'app') {
        $InstallRoot = Split-Path $AppDir -Parent
    } else {
        $InstallRoot = 'D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE'
    }
}
$Paths = [ordered]@{
    Root    = $InstallRoot
    App     = $AppDir
    Tools   = Join-Path $InstallRoot 'tools'
    Models  = Join-Path $InstallRoot 'models'
    Data    = Join-Path $InstallRoot 'data'
    Media   = Join-Path $InstallRoot 'data\media'
    Work    = Join-Path $InstallRoot 'data\work'
    Backups = Join-Path $InstallRoot 'data\backups'
    Logs    = Join-Path $InstallRoot 'data\logs'
    Run     = Join-Path $InstallRoot 'data\run'
    PgData  = Join-Path $InstallRoot 'pgdata'
    Config  = Join-Path $InstallRoot 'config'
    Guides  = Join-Path $InstallRoot 'Guides'
}
$ConfigFile = Join-Path $Paths.Config 'tubeforge.toml'
$VenvScripts = Join-Path $AppDir '.venv\Scripts'
$Processes = @(
    @{ Name = 'api';          Exe = 'tubeforge-api.exe';    Args = @() },
    @{ Name = 'worker-light'; Exe = 'tubeforge-worker.exe'; Args = @('--queues', 'light') },
    @{ Name = 'worker-heavy'; Exe = 'tubeforge-worker.exe'; Args = @('--queues', 'heavy') },
    # T4 (ADR-0055): the Team hub, Admin PC only. It listens on this PC's Tailscale address only and
    # stops at once (and says why) when the hub is off in Settings or Tailscale is not running.
    @{ Name = 'hub';          Exe = 'tubeforge-hub.exe';    Args = @(); Optional = $true }
)
$HubPort = 8766

function Write-Check([string]$Name, [string]$Level, [string]$Detail) {
    $color = @{ OK = 'Green'; WARN = 'Yellow'; FAIL = 'Red'; INFO = 'Cyan' }[$Level]
    Write-Host ('[{0,-4}] {1,-28} {2}' -f $Level, $Name, $Detail) -ForegroundColor $color
}

function Find-Psql {
    $cmd = Get-Command psql -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = Get-ChildItem 'C:\Program Files\PostgreSQL\*\bin\psql.exe' -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending
    if ($candidates) { return $candidates[0].FullName }
    return $null
}

function Backup-DatabaseBeforeMigration {
    # Owner rule (2026-12-25): back up the database before anything changes it. A full copy goes to
    # data\backups\db-before-update-<time>.dump (pg_dump custom format, the tubeforge role logs in
    # through pgpass.conf as for psql). Nothing is ever deleted. Restore: pg_restore --clean -d tubeforge <file>.
    $psql = Find-Psql
    if (-not $psql) { throw 'PostgreSQL client (psql) not found. Install PostgreSQL 16 first.' }
    $pgDump = Join-Path (Split-Path -Parent $psql) 'pg_dump.exe'
    if (-not (Test-Path -LiteralPath $pgDump)) { $pgDump = 'pg_dump' }
    $file = Join-Path $Paths.Backups ('db-before-update-{0}.dump' -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
    & $pgDump -w -h 127.0.0.1 -p 5432 -U tubeforge -d tubeforge -Fc -f $file
    if ($LASTEXITCODE -ne 0) { throw "database backup failed (pg_dump); nothing was changed. File: $file" }
    Write-Check 'Database backup' 'OK' $file
}

function Find-Ffmpeg {
    # Installed by setup (tubeforge-admin fetch-ffmpeg, ADR-0038), or one the owner put in tools\.
    foreach ($local in @((Join-Path $Paths.Data 'tools\ffmpeg\ffmpeg.exe'), (Join-Path $Paths.Tools 'ffmpeg.exe'))) {
        if (Test-Path -LiteralPath $local) { return $local }
    }
    $cmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

function Set-TubeForgeEnvironment {
    $env:TUBEFORGE_HOME = $Paths.Root
    $env:TUBEFORGE_CONFIG = $ConfigFile
    $env:TUBEFORGE_PORT = "$Port"
    $env:PYTHONUTF8 = '1'
    $ffmpeg = Find-Ffmpeg
    if ($ffmpeg) { $env:TUBEFORGE_FFMPEG = $ffmpeg }  # the render worker uses this copy
}

# ---------------------------------------------------------------- doctor
function Invoke-Doctor {
    $failed = $false
    Write-Host "TubeForge doctor - install root: $($Paths.Root)" -ForegroundColor Cyan

    $os = Get-CimInstance Win32_OperatingSystem
    $build = [int]$os.BuildNumber
    if ($build -ge 19045) { Write-Check 'Windows build' 'OK' "$($os.Caption) build $build" }
    else { Write-Check 'Windows build' 'WARN' "build $build - Windows 10 22H2 (19045) or newer is required for ESU updates" }
    if ($os.Caption -like '*Windows 10*') {
        Write-Check 'Security updates' 'INFO' 'Windows 10: enrol in the free Consumer ESU programme (Settings > Windows Update)'
    }

    $ramGb = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
    if ($ramGb -ge 7.5) { Write-Check 'RAM' 'OK' "$ramGb GB" } else { Write-Check 'RAM' 'WARN' "$ramGb GB (8 GB recommended)" }

    $qualifier = Split-Path -Path $Paths.Root -Qualifier
    $drive = Get-PSDrive -Name $qualifier.TrimEnd(':') -ErrorAction SilentlyContinue
    if (-not $drive) { Write-Check 'Install drive' 'FAIL' "$qualifier not found"; $failed = $true }
    else {
        $freeGb = [math]::Round($drive.Free / 1GB, 1)
        if ($freeGb -ge 60) { Write-Check "Free space on $qualifier" 'OK' "$freeGb GB" }
        else { Write-Check "Free space on $qualifier" 'WARN' "$freeGb GB (60 GB recommended)" }
    }

    if (Test-Path -LiteralPath (Join-Path $AppDir 'pyproject.toml')) { Write-Check 'Program files' 'OK' $AppDir }
    else { Write-Check 'Program files' 'FAIL' "pyproject.toml not found in $AppDir"; $failed = $true }

    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if ($uv) { Write-Check 'uv (Python manager)' 'OK' (& uv --version) }
    else { Write-Check 'uv (Python manager)' 'FAIL' 'install: winget install --id=astral-sh.uv -e'; $failed = $true }

    $psql = Find-Psql
    if ($psql) { Write-Check 'PostgreSQL client' 'OK' $psql }
    else { Write-Check 'PostgreSQL client' 'FAIL' 'install PostgreSQL 16 from postgresql.org (data directory on D:)'; $failed = $true }
    $svc = Get-Service -Name 'postgresql*' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($svc) { Write-Check 'PostgreSQL service' $(if ($svc.Status -eq 'Running') { 'OK' } else { 'WARN' }) "$($svc.Name): $($svc.Status)" }
    else { Write-Check 'PostgreSQL service' 'WARN' 'no Windows service found' }
    if (Test-DatabasePort) { Write-Check 'Database port' 'OK' '127.0.0.1:5432 answers' }
    elseif ($svc) { Write-Check 'Database port' 'WARN' '127.0.0.1:5432 does not answer - run: tubeforge.ps1 repair-db' }
    if ($psql) { Test-DatabaseLocalOnly $psql | Out-Null }

    $ffmpeg = Find-Ffmpeg
    if ($ffmpeg) { Write-Check 'FFmpeg' 'OK' $ffmpeg } else { Write-Check 'FFmpeg' 'WARN' 'not found - run setup (it installs FFmpeg for video rendering)' }

    $pnpm = Get-Command pnpm -ErrorAction SilentlyContinue
    if ($pnpm) { Write-Check 'pnpm (web build)' 'OK' (& pnpm --version) } else { Write-Check 'pnpm (web build)' 'WARN' 'not found - dashboard shows a placeholder until built' }

    try {
        $tz = (Get-TimeZone).Id
        Write-Check 'Time zone' 'INFO' $tz
    } catch { Write-Check 'Time zone' 'WARN' 'unknown' }

    if ($failed) { Write-Host 'Doctor found blocking problems (FAIL).' -ForegroundColor Red; return 1 }
    Write-Host 'Doctor finished: no blocking problems.' -ForegroundColor Green
    return 0
}

# ---------------------------------------------------------------- setup
function New-RandomSecret([int]$Bytes = 24) {
    $buffer = New-Object byte[] $Bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($buffer)
    $rng.Dispose()
    return ([Convert]::ToBase64String($buffer)).Replace('+', 'A').Replace('/', 'B').Replace('=', '')
}

function Get-Edition {
    # 'admin' unless config\tubeforge.toml says edition = "team" (ADR-0055).
    if (Test-Path -LiteralPath $ConfigFile) {
        foreach ($line in [System.IO.File]::ReadAllLines($ConfigFile)) {
            if ($line -match '^\s*edition\s*=\s*"(admin|team)"') { return $Matches[1] }
        }
    }
    return 'admin'
}

function Set-Edition([string]$Value) {
    # Keep every other line of the config; replace or add the edition line.
    $lines = @([System.IO.File]::ReadAllLines($ConfigFile) | Where-Object { $_ -notmatch '^\s*edition\s*=' })
    $lines += ('edition = "{0}"' -f $Value)
    [System.IO.File]::WriteAllText($ConfigFile, ($lines -join "`r`n") + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
}

function Write-Config {
    if (Test-Path -LiteralPath $ConfigFile) {
        Write-Check 'Config' 'OK' "kept existing $ConfigFile"
        if ($Edition -and $Edition -ne (Get-Edition)) {
            Set-Edition $Edition
            Write-Check 'Edition' 'OK' "changed to $Edition"
        }
        return
    }
    $webDist = Join-Path $AppDir 'apps\web\dist'
    # TOML literal strings ('...') keep backslashes as-is. No secrets in this file.
    $content = @(
        '# TubeForge settings (non-secret). Secrets are never stored here.',
        'env = "prod"',
        ("home_dir = '{0}'" -f $Paths.Root),
        ("web_dist_dir = '{0}'" -f $webDist),
        'database_url = "postgresql+psycopg://tubeforge@127.0.0.1:5432/tubeforge"',
        'log_level = "INFO"',
        ('edition = "{0}"' -f $(if ($Edition) { $Edition } else { 'admin' }))
    ) -join "`r`n"
    [System.IO.File]::WriteAllText($ConfigFile, $content + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
    Write-Check 'Config' 'OK' "created $ConfigFile"
}

$PsqlSuper = @('-w', '-h', '127.0.0.1', '-p', '5432', '-U', 'postgres', '-v', 'ON_ERROR_STOP=1')
$SqlAuditorRole = "DO `$`$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'tf_auditor') THEN CREATE ROLE tf_auditor NOLOGIN; END IF; END `$`$;"

function Connect-PostgresSuperuser([string]$psql, [switch]$Optional) {
    # Leaves the superuser password in $env:PGPASSWORD for the caller, which removes it in `finally`.
    # -Optional: pressing Enter (or -NonInteractive without the variable) skips; returns $false.
    # -w = never let psql prompt by itself: a failed login must stop here with a clear
    # message, not fall through to a second prompt or write a pgpass entry for a role
    # that was never created.
    $superPassword = $null
    if ($NonInteractive) {
        $superPassword = $env:TUBEFORGE_PG_SUPERUSER_PASSWORD
        if (-not $superPassword -and $Optional) { return $false }
        if (-not $superPassword) { throw 'TUBEFORGE_PG_SUPERUSER_PASSWORD is required with -NonInteractive' }
        $env:PGPASSWORD = $superPassword
        & $psql @PsqlSuper -tA -c 'SELECT 1' | Out-Null
        if ($LASTEXITCODE -ne 0) { Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue; throw 'PostgreSQL login as "postgres" failed.' }
    } else {
        # The one-click installer (install-tubeforge.ps1) already checked the password and passes it
        # here for this run only, so the owner types it once. A wrong one falls back to asking.
        if ($env:TUBEFORGE_PG_SUPERUSER_PASSWORD) {
            $env:PGPASSWORD = $env:TUBEFORGE_PG_SUPERUSER_PASSWORD
            & $psql @PsqlSuper -tA -c 'SELECT 1' | Out-Null
            if ($LASTEXITCODE -eq 0) { return $true }
            Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
        }
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            $prompt = 'PostgreSQL "postgres" password (the one you chose in the PostgreSQL installer; a star shows per character, paste with right-click or Ctrl+V)'
            if ($Optional) { $prompt += ' - or just press Enter to skip' }
            $candidate = ConvertFrom-SecurePassword (Read-Host $prompt -AsSecureString)
            if (-not $candidate -and $Optional) { return $false }
            if (-not $candidate) { Write-Check 'Database login' 'WARN' 'empty password - type it, then press Enter'; continue }
            $env:PGPASSWORD = $candidate
            & $psql @PsqlSuper -tA -c 'SELECT 1' | Out-Null
            if ($LASTEXITCODE -eq 0) { $superPassword = $candidate; break }
            Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
            Write-Check 'Database login' 'WARN' "password not accepted (attempt $attempt of 3)"
        }
        $candidate = $null
        if (-not $superPassword -and $Optional) { return $false }
        if (-not $superPassword) { throw 'Could not log in to PostgreSQL as "postgres". Nothing was changed. Check the password and run setup again.' }
    }
    $superPassword = $null
    return $true
}

function Initialize-RestoreTestRight([string]$psql, [switch]$Required) {
    # Phase 15 step A (ADR-0054): the restore test restores a backup into its own scratch database
    # (tubeforge_restore_test) and removes it again, so the tubeforge role may create databases.
    # New installs get this when the role is made; older ones need the "postgres" password once.
    # Optional: without it backups still work, only the restore test says what is missing.
    $can = & $psql -w -h 127.0.0.1 -p 5432 -U tubeforge -d tubeforge -tA -c 'SELECT rolcreatedb FROM pg_roles WHERE rolname = current_user'
    if ($LASTEXITCODE -eq 0 -and "$can".Trim() -eq 't') {
        Write-Check 'Restore test' 'OK' 'TubeForge can make its test database'
        return $true
    }
    Write-Check 'Restore test' 'INFO' 'allow the backup restore test (needs the "postgres" password once)'
    $done = $false
    try {
        if (Connect-PostgresSuperuser $psql -Optional:(-not $Required)) {
            & $psql @PsqlSuper -q -c 'ALTER ROLE tubeforge CREATEDB' | Out-Null
            $done = ($LASTEXITCODE -eq 0)
        }
    } finally {
        Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    }
    if ($done) {
        $can = & $psql -w -h 127.0.0.1 -p 5432 -U tubeforge -d tubeforge -tA -c 'SELECT rolcreatedb FROM pg_roles WHERE rolname = current_user'
        $done = ($LASTEXITCODE -eq 0 -and "$can".Trim() -eq 't')
    }
    if ($done) { Write-Check 'Restore test' 'OK' 'allowed - press Test restore in Settings > Backups' }
    else { Write-Check 'Restore test' 'WARN' 'not allowed yet - backups still run; run: tubeforge.ps1 allow-restore-test' }
    return $done
}

function Test-DatabaseLocalOnly([string]$psql) {
    # Phase 15 step B (OAUTH_SECURITY §6): PostgreSQL should listen on this PC only. The EDB
    # installer's default is '*' (its login rules still refuse other devices, but this closes the door).
    # Windows PowerShell turns psql's message on stderr into a stopping error under 'Stop' (doctor runs
    # before setup in CI, when the login fails): read it with 'Continue' and judge by the exit code.
    $ErrorActionPreference = 'Continue'
    $value = & $psql -w -h 127.0.0.1 -p 5432 -U tubeforge -d tubeforge -tA -c 'SHOW listen_addresses' 2>$null
    if ($LASTEXITCODE -ne 0) { Write-Check 'Database reach' 'INFO' 'could not read the setting (run setup first)'; return $null }
    $parts = @("$value".Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    $local = @($parts | Where-Object { $_ -notin @('localhost', '127.0.0.1', '::1') }).Count -eq 0
    if ($local -and $parts.Count -gt 0) { Write-Check 'Database reach' 'OK' 'answers only this PC'; return $true }
    Write-Check 'Database reach' 'WARN' "listens on '$("$value".Trim())' - run: tubeforge.ps1 db-local-only"
    return $false
}

function Invoke-DbLocalOnly {
    # Asks for the "postgres" password once, sets listen_addresses = '127.0.0.1' (kept in
    # postgresql.auto.conf) and says to restart the PC, which restarts PostgreSQL with it.
    $psql = Find-Psql
    if (-not $psql) { Write-Check 'Database reach' 'FAIL' 'PostgreSQL client not found'; return 1 }
    if (Test-DatabaseLocalOnly $psql) { return 0 }
    $done = $false
    try {
        if (Connect-PostgresSuperuser $psql) {
            # '127.0.0.1', not 'localhost': on some Windows PCs 'localhost' is only ::1, and then
            # TubeForge (which uses 127.0.0.1) cannot reach its database (owner report 2026-12-26).
            & $psql @PsqlSuper -q -c "ALTER SYSTEM SET listen_addresses = '127.0.0.1'" | Out-Null
            $done = ($LASTEXITCODE -eq 0)
        }
    } finally {
        Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    }
    if ($done) {
        Write-Check 'Database reach' 'OK' 'saved - restart the PC once; then the database answers only this PC'
        return 0
    }
    Write-Check 'Database reach' 'WARN' 'not changed - try again and type the "postgres" password'
    return 1
}

function Test-DatabasePort([string]$Address = '127.0.0.1') {
    # A quick knock on PostgreSQL's port (2 seconds), without a password.
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $wait = $client.BeginConnect($Address, 5432, $null, $null)
        if (-not $wait.AsyncWaitHandle.WaitOne(2000)) { return $false }
        $client.EndConnect($wait)
        return $true
    } catch { return $false } finally { $client.Close() }
}

function Invoke-Elevated([string]$Command) {
    # Starting or restarting a Windows service needs administrator rights: Windows asks you to allow it.
    $proc = Start-Process -FilePath 'powershell.exe' -Verb RunAs -Wait -PassThru -WindowStyle Hidden `
        -ArgumentList @('-NoProfile', '-Command', $Command)
    return ($proc.ExitCode -eq 0)
}

function Invoke-RepairDb {
    # Owner report 2026-12-26: the dashboard said "The TubeForge backend is not responding". The page
    # loaded (the API runs) but every request needs the database, which did not answer on 127.0.0.1.
    # Causes this repairs: the PostgreSQL service is stopped (after a restart), or it listens on ::1
    # only (listen_addresses 'localhost' on some Windows PCs, set by an earlier db-local-only).
    if (Test-DatabasePort) { Write-Check 'Database' 'OK' 'answers on 127.0.0.1:5432'; return 0 }
    $svc = Get-Service -Name 'postgresql*' -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $svc) { Write-Check 'Database' 'FAIL' 'no PostgreSQL service on this PC - install PostgreSQL 16'; return 1 }
    if ($svc.Status -ne 'Running') {
        Write-Check 'Database' 'INFO' "$($svc.Name) is $($svc.Status) - starting it (Windows asks you to allow this: click Yes)"
        if (-not $NonInteractive) { Invoke-Elevated "Set-Service -Name '$($svc.Name)' -StartupType Automatic; Start-Service -Name '$($svc.Name)'" | Out-Null }
        else { Start-Service -InputObject $svc }
        for ($i = 0; $i -lt 15 -and -not (Test-DatabasePort); $i++) { Start-Sleep -Seconds 1 }
        if (Test-DatabasePort) { Write-Check 'Database' 'OK' 'started; it now starts with Windows too'; return 0 }
    }
    $psql = Find-Psql
    if ($psql -and (Test-DatabasePort '::1')) {
        Write-Check 'Database' 'INFO' 'answers only on ::1 (not 127.0.0.1) - setting it to 127.0.0.1'
        $done = $false
        $script:PsqlSuper = @('-w', '-h', '::1', '-p', '5432', '-U', 'postgres', '-v', 'ON_ERROR_STOP=1')
        try {
            if (Connect-PostgresSuperuser $psql) {
                & $psql @PsqlSuper -q -c "ALTER SYSTEM SET listen_addresses = '127.0.0.1'" | Out-Null
                $done = ($LASTEXITCODE -eq 0)
            }
        } finally {
            Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
            $script:PsqlSuper = @('-w', '-h', '127.0.0.1', '-p', '5432', '-U', 'postgres', '-v', 'ON_ERROR_STOP=1')
        }
        if ($done) {
            Write-Check 'Database' 'INFO' 'restarting PostgreSQL (Windows asks you to allow this: click Yes)'
            Invoke-Elevated "Restart-Service -Name '$($svc.Name)' -Force" | Out-Null
            for ($i = 0; $i -lt 15 -and -not (Test-DatabasePort); $i++) { Start-Sleep -Seconds 1 }
        }
        if (Test-DatabasePort) { Write-Check 'Database' 'OK' 'answers on 127.0.0.1 again'; return 0 }
    }
    Write-Check 'Database' 'FAIL' 'still not answering - restart the PC, then run: tubeforge.ps1 repair-db (send the lines above if it stays red)'
    return 1
}

function Invoke-AllowRestoreTest {
    # Owner report 2026-12-26: the restore test said it could not make its test database. This does
    # only that one step (no update, no restart) and asks for the "postgres" password plainly.
    Write-Host 'Allow the restore test: TubeForge may create (and remove) its own test database.'
    if (Initialize-RestoreTestRight (Find-Psql) -Required) { return 0 }
    return 1
}

function Initialize-AuditorRole([string]$psql) {
    # Phase 11 step D (AUDIT_AND_POLICY_SPEC §5.2, ADR-0040): the final checks write their results as
    # their own database role, tf_auditor. Runs after the migrations. Creating the role needs the
    # PostgreSQL "postgres" password; without it TubeForge keeps working (the database then accepts
    # results marked by the final checks instead), so this step never stops setup.
    $sqlReady = 'SELECT tf_auditor_ready()'
    $ready = & $psql -w -h 127.0.0.1 -p 5432 -U tubeforge -d tubeforge -tA -c $sqlReady
    if ($LASTEXITCODE -eq 0 -and "$ready".Trim() -eq 't') {
        Write-Check 'Auditor role' 'OK' 'tf_auditor ready'
        return
    }
    Write-Check 'Auditor role' 'INFO' 'optional: the final checks can get their own database role (needs the "postgres" password)'
    $done = $false
    try {
        if (Connect-PostgresSuperuser $psql -Optional) {
            & $psql @PsqlSuper -q -c $SqlAuditorRole | Out-Null
            if ($LASTEXITCODE -eq 0) { & $psql @PsqlSuper -q -c 'GRANT tf_auditor TO tubeforge' | Out-Null }
            if ($LASTEXITCODE -eq 0) { & $psql @PsqlSuper -d tubeforge -q -c 'GRANT SELECT, INSERT ON audit_reports TO tf_auditor' | Out-Null }
            $done = ($LASTEXITCODE -eq 0)
        }
    } finally {
        Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    }
    if ($done) { Write-Check 'Auditor role' 'OK' 'tf_auditor created' }
    else { Write-Check 'Auditor role' 'WARN' 'skipped - TubeForge works without it; run setup again if you find the "postgres" password' }
}

function Initialize-Database {
    $psql = Find-Psql
    if (-not $psql) { throw 'PostgreSQL client (psql) not found. Install PostgreSQL 16 first.' }

    # Password for the 'tubeforge' role lives only in the user's libpq password file
    # (%APPDATA%\postgresql\pgpass.conf), never in TubeForge config or the repository.
    $pgpassDir = Join-Path $env:APPDATA 'postgresql'
    $pgpass = Join-Path $pgpassDir 'pgpass.conf'
    New-Item -ItemType Directory -Force -Path $pgpassDir | Out-Null
    $existing = ''
    if (Test-Path -LiteralPath $pgpass) { $existing = Get-Content -LiteralPath $pgpass -Raw }
    if ($existing -match '(?m)^127\.0\.0\.1:5432:tubeforge:tubeforge:') {
        Write-Check 'Database login' 'OK' 'pgpass entry exists'
        return
    }

    Connect-PostgresSuperuser $psql | Out-Null
    $rolePassword = New-RandomSecret
    try {
        $sqlRole = "DO `$`$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'tubeforge') THEN CREATE ROLE tubeforge LOGIN CREATEDB; END IF; END `$`$;"
        & $psql @PsqlSuper -q -c $sqlRole | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'creating the tubeforge role failed' }
        & $psql @PsqlSuper -q -c ("ALTER ROLE tubeforge PASSWORD '{0}'" -f $rolePassword) | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'setting the tubeforge role password failed' }
        $exists = & $psql @PsqlSuper -tA -c "SELECT 1 FROM pg_database WHERE datname = 'tubeforge'"
        if ($LASTEXITCODE -ne 0) { throw 'checking for the tubeforge database failed' }
        if (-not $exists) {
            & $psql @PsqlSuper -q -c 'CREATE DATABASE tubeforge OWNER tubeforge' | Out-Null
            if ($LASTEXITCODE -ne 0) { throw 'creating the tubeforge database failed' }
        }
        & $psql @PsqlSuper -q -c $SqlAuditorRole | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'creating the tf_auditor role failed' }
        & $psql @PsqlSuper -q -c 'GRANT tf_auditor TO tubeforge' | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'granting the tf_auditor role failed' }
    } finally {
        Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    }
    Add-Content -LiteralPath $pgpass -Value ("127.0.0.1:5432:tubeforge:tubeforge:{0}" -f $rolePassword) -Encoding ASCII
    Write-Check 'Database' 'OK' "role and database 'tubeforge' ready; password stored in $pgpass"
}

function Invoke-Setup {
    # A running API or worker locks its .exe in .venv\Scripts, and then `uv sync` cannot replace it
    # ("being used by another process", os error 32). Stop TubeForge first; start it again at the end.
    $wasRunning = @($Processes | Where-Object { Get-RunningProcess $_.Name }).Count -gt 0
    if ($wasRunning) {
        Write-Check 'TubeForge' 'INFO' 'running - stopping it so setup can update its files'
        Invoke-Stop
        Start-Sleep -Seconds 2
    }
    foreach ($key in $Paths.Keys) {
        if ($key -ne 'App') { New-Item -ItemType Directory -Force -Path $Paths[$key] | Out-Null }
    }
    Write-Check 'Folders' 'OK' "created under $($Paths.Root)"
    Copy-Guides
    Write-Config
    Set-TubeForgeEnvironment

    Push-Location -LiteralPath $AppDir
    try {
        # Keep uv's cache on the same drive as the venv (D:), as DEPLOYMENT_GUIDE §2.4 says.
        # This also lets uv hardlink instead of copying (no 'Failed to hardlink' warning).
        $env:UV_CACHE_DIR = Join-Path $AppDir '.cache\uv'
        & uv sync --frozen --no-dev
        if ($LASTEXITCODE -ne 0) { throw 'uv sync failed' }
        Write-Check 'Python environment' 'OK' (Join-Path $AppDir '.venv')

        # update runs this too: a stopped database (after a restart) is started first (owner report 2026-12-26).
        if (-not (Test-DatabasePort) -and (Invoke-RepairDb) -ne 0) { throw 'the database does not answer (see the lines above)' }
        Initialize-Database
        Backup-DatabaseBeforeMigration
        & (Join-Path $VenvScripts 'tubeforge-db.exe') upgrade
        if ($LASTEXITCODE -ne 0) { throw 'database migration failed' }
        Write-Check 'Database schema' 'OK' 'migrations applied'
        Initialize-AuditorRole (Find-Psql)
        Initialize-RestoreTestRight (Find-Psql) | Out-Null

        # Master key in Windows Credential Manager (encrypts tokens, keys and the 2FA secret).
        & (Join-Path $VenvScripts 'tubeforge-admin.exe') init-keys
        if ($LASTEXITCODE -ne 0) { throw 'creating the master key failed' }
        Write-Check 'Master key' 'OK' 'Windows Credential Manager: TubeForge / master-key-v1'
        if ((Get-Edition) -eq 'team') {
            # A worker PC (ADR-0055): no Admin account here; the dashboard asks for this PC's licence.
            Write-Check 'Edition' 'OK' 'Team (a worker PC): it opens with a licence from your Admin'
            & (Join-Path $VenvScripts 'tubeforge-admin.exe') pc-code
            if ($LASTEXITCODE -eq 0) { Write-Check 'PC code' 'OK' 'send the code above to your Admin (also shown in the dashboard)' }
            else { Write-Check 'PC code' 'WARN' 'not readable now; the dashboard shows it after a restart' }
        } else {
            # The Admin key signs licences for worker PCs; sealed with the master key, so backups carry it.
            & (Join-Path $VenvScripts 'tubeforge-admin.exe') init-admin-key
            # Only the owner's PC is an Admin PC (owner, 2026-12-27): a new Admin PC comes only from the
            # owner's backup and key file (install-tubeforge.ps1, "move"); team PCs use -Edition team.
            if ($LASTEXITCODE -ne 0) { throw 'this PC cannot become an Admin PC (the reason is above). For a team member PC run: setup -Edition team. For a new Admin PC with an Admin licence: install-new-admin-pc.ps1' }
            Write-Check 'Admin key' 'OK' 'signs PC licences for your team (in every backup)'
            Initialize-Owner
        }

        # Local similarity model for ideas and scripts (ADR-0029): one-time ~512 MB download, checked.
        # Optional: without it TubeForge uses a simpler similarity check, so a failure only warns.
        & (Join-Path $VenvScripts 'tubeforge-admin.exe') fetch-models
        if ($LASTEXITCODE -eq 0) { Write-Check 'Similarity model' 'OK' 'data\models\potion-multilingual-128M' }
        else { Write-Check 'Similarity model' 'WARN' 'not downloaded; run setup again later (TubeForge still works)' }

        # FFmpeg for video rendering (ADR-0038): a pinned build, ~92 MB once, checked by sha256.
        & (Join-Path $VenvScripts 'tubeforge-admin.exe') fetch-ffmpeg
        if ($LASTEXITCODE -eq 0) { Write-Check 'FFmpeg' 'OK' 'data\tools\ffmpeg' }
        else { Write-Check 'FFmpeg' 'WARN' 'not installed; videos cannot be rendered until setup runs again' }

        # SEMRS brand kit pictures into the asset library (ADR-0044); skips what is already there.
        & (Join-Path $VenvScripts 'tubeforge-admin.exe') import-brand-kit
        if ($LASTEXITCODE -eq 0) { Write-Check 'SEMRS brand kit' 'OK' 'in the Asset Library; files in brand-kits\semrs' }
        else { Write-Check 'SEMRS brand kit' 'WARN' 'not added to the library; run setup again later' }

        # Free TTS voices (ADR-0033): Kokoro (EN/ES/FR) and Piper (DE, UR) in their own environment,
        # ~700 MB for all 5 languages, checked by sha256. Optional: without them you record the narration yourself.
        & (Join-Path $VenvScripts 'tubeforge-admin.exe') fetch-voices
        if ($LASTEXITCODE -eq 0) { Write-Check 'Voices (TTS)' 'OK' 'data\tools\tts, data\models\tts' }
        else { Write-Check 'Voices (TTS)' 'WARN' 'not installed; run setup again later (recording still works)' }
        # Your own voice clone (ADR-0019): OpenVoice V2 + local speech-to-text, ~1.5 GB, only if asked.
        if ($env:TUBEFORGE_VOICE_CLONE -eq '1' -or (-not $NonInteractive -and
            (Read-Host 'Install your own-voice clone too? About 1.5 GB (y/N)') -match '^[yY]')) {
            & (Join-Path $VenvScripts 'tubeforge-admin.exe') fetch-voices --clone
            if ($LASTEXITCODE -eq 0) { Write-Check 'Voice clone' 'OK' 'your voice can narrate after consent' }
            else { Write-Check 'Voice clone' 'WARN' 'not installed; run tubeforge.ps1 install-voice-clone later' }
        }

        Build-Dashboard | Out-Null
    } finally { Pop-Location }

    if (-not $NonInteractive) { New-DesktopShortcut }
    if ($wasRunning) {
        Write-Host "Setup complete. Starting TubeForge again..." -ForegroundColor Green
        Invoke-Start
    } else {
        Write-Host "Setup complete. Start TubeForge with: tubeforge.ps1 start" -ForegroundColor Green
    }
}

function Get-HeadCommit {
    # The short commit the app folder is on ('' when unknown).
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { return '' }
    if (-not (Test-Path -LiteralPath (Join-Path $AppDir '.git'))) { return '' }
    $sha = & git -C $AppDir rev-parse --short=12 HEAD
    if ($LASTEXITCODE -ne 0 -or -not $sha) { return '' }
    return ([string]$sha).Trim()
}

function Get-DashboardVersion {
    # The commit the web pages in apps\web\dist were built from ('' when unknown or not built).
    $file = Join-Path $AppDir 'apps\web\dist\tubeforge-version.txt'
    if (-not (Test-Path -LiteralPath $file)) { return '' }
    return ([string](Get-Content -LiteralPath $file -TotalCount 1)).Trim()
}

function Build-Dashboard {
    # Owner report 2026-12-08 ("build again and again, it shows the old version"): a failed web
    # build used to leave the old pages in place without a word. Now every step is checked, the
    # build is stamped with its commit, and a failure says plainly that the pages are still old.
    $web = Join-Path $AppDir 'apps\web'
    $pnpm = @()
    if (Get-Command pnpm -ErrorAction SilentlyContinue) { $pnpm = @('pnpm') }
    elseif (Get-Command corepack -ErrorAction SilentlyContinue) {
        # Node.js ships corepack; it runs the pnpm version named in package.json (free).
        $env:COREPACK_ENABLE_DOWNLOAD_PROMPT = '0'
        $pnpm = @('corepack', 'pnpm')
    }
    if ($pnpm.Count -eq 0) {
        Write-Check 'Dashboard build' 'FAIL' 'pnpm and Node.js not found - the web pages were NOT rebuilt (install Node.js 22 LTS from nodejs.org, then run update again)'
        return $false
    }
    $exe = $pnpm[0]
    $pre = @($pnpm | Select-Object -Skip 1)
    $version = Get-HeadCommit
    # Run inside apps\web: corepack reads the pnpm version from the package.json of the folder it
    # starts in. Started from the app folder it took the newest pnpm, which the web project refuses
    # (ERR_PNPM_BAD_PM_VERSION; found by the clean-install CI job, Phase 15 step D).
    Push-Location -LiteralPath $web
    try {
        & $exe @pre install --frozen-lockfile | Out-Host  # shown, not swallowed: the caller discards this function's output
        if ($LASTEXITCODE -ne 0) {
            Write-Check 'Dashboard build' 'FAIL' 'installing the web packages failed - the browser still shows the OLD pages. Send the messages above.'
            return $false
        }
        & $exe @pre build | Out-Host  # shown, not swallowed: the caller discards this function's output
        if ($LASTEXITCODE -ne 0) {
            Write-Check 'Dashboard build' 'FAIL' 'building the web pages failed - the browser still shows the OLD pages. Send the messages above.'
            return $false
        }
    } finally { Pop-Location }
    if ($version) {
        Set-Content -LiteralPath (Join-Path $web 'dist\tubeforge-version.txt') -Value $version -Encoding ASCII
    }
    Write-Check 'Dashboard build' 'OK' "apps\web\dist (built from $version)"
    return $true
}

function Test-DashboardCurrent {
    # OK when the web pages were built from the commit the app folder is on.
    $head = Get-HeadCommit
    $built = Get-DashboardVersion
    if (-not (Test-Path -LiteralPath (Join-Path $AppDir 'apps\web\dist\index.html'))) {
        # Not built at all: the browser shows a plain "TubeForge is running" page that says so.
        Write-Check 'Web pages' 'WARN' 'not built yet - run update (or setup) again'
        return $true
    }
    if (-not $head) { Write-Check 'Web pages' 'INFO' 'built (version unknown: not a git install)'; return $true }
    if ($built -eq $head) { Write-Check 'Web pages' 'OK' "built from the installed version ($head)"; return $true }
    if (-not $built) { $built = 'an older version' }
    Write-Check 'Web pages' 'FAIL' "OLD - built from $built, but the app is $head. Run update again; if it repeats, send the red lines."
    return $false
}

function Read-OwnerPassword([string]$Email, [string]$Name) {
    # Gap G5 (owner, Phase 1: "the hidden password prompt is awkward, paste unreliable"): PowerShell asks,
    # showing a star for every character; paste with a right-click or Ctrl+V. TubeForge says what it
    # needs first and why a password is not accepted, then asks for it once more to be sure.
    # The password is handed over in this window's environment only and removed straight after.
    $admin = Join-Path $VenvScripts 'tubeforge-admin.exe'
    Write-Host 'Choose your TubeForge password: at least 12 characters and hard to guess, for example 3 or 4'
    Write-Host 'unrelated words with a number. A star shows for every character; paste with right-click or Ctrl+V.'
    for ($attempt = 1; $attempt -le 5; $attempt++) {
        $first = ConvertFrom-SecurePassword (Read-Host 'Password' -AsSecureString)
        if (-not $first) { Write-Check 'Password' 'WARN' 'empty - type a password, then press Enter'; continue }
        $env:TUBEFORGE_OWNER_PASSWORD = $first
        # Owner report 2026-12-31: Windows PowerShell drops an empty argument, so "--name ''" reached
        # the checker as "--name" with no value and every password was refused. Pass it only when set.
        $checkArgs = @('check-password', '--email', $Email)
        if ($Name) { $checkArgs += @('--name', $Name) }
        $problems = @(& $admin @checkArgs 2>&1)
        if ($LASTEXITCODE -ne 0) {
            Remove-Item Env:\TUBEFORGE_OWNER_PASSWORD -ErrorAction SilentlyContinue
            Write-Check 'Password' 'WARN' ("not accepted: " + ($problems -join ' '))
            continue
        }
        $second = ConvertFrom-SecurePassword (Read-Host 'Type the same password again' -AsSecureString)
        if ($second -ceq $first) { return $true }
        Remove-Item Env:\TUBEFORGE_OWNER_PASSWORD -ErrorAction SilentlyContinue
        Write-Check 'Password' 'WARN' 'the two passwords differ - try again'
    }
    throw 'No password was chosen. Nothing was created; run setup again.'
}

function ConvertFrom-SecurePassword([securestring]$Secure) {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

function Initialize-Owner {
    $admin = Join-Path $VenvScripts 'tubeforge-admin.exe'
    & $admin has-owner
    if ($LASTEXITCODE -eq 0) { Write-Check 'Owner account' 'OK' 'exists'; return }
    if ($env:TUBEFORGE_NEW_ADMIN -eq '1') {
        # A new Admin PC (C3, D-18): the Admin account is made when the owner's Admin licence is pasted.
        Write-Check 'Owner account' 'INFO' 'made when you paste the Admin licence from the owner (dashboard)'
        return
    }
    if ($env:TUBEFORGE_RESTORE_PENDING -eq '1') {
        # Moving from an old PC (install-tubeforge.ps1, "Move from my old PC"): the restore brings the
        # real account back, so no throwaway account is made here.
        Write-Check 'Owner account' 'INFO' 'comes back with your backup (restore is next)'
        return
    }
    if ($NonInteractive) {
        if (-not $env:TUBEFORGE_OWNER_EMAIL -or -not $env:TUBEFORGE_OWNER_PASSWORD) {
            Write-Check 'Owner account' 'WARN' 'not created (set TUBEFORGE_OWNER_EMAIL and TUBEFORGE_OWNER_PASSWORD)'
            return
        }
        & $admin create-owner --email $env:TUBEFORGE_OWNER_EMAIL --name 'Owner'
    } else {
        Write-Host 'Create the owner account (you sign in to the dashboard with it).' -ForegroundColor Cyan
        $email = Read-Host 'Your e-mail address'
        $name = Read-Host 'Your name (shown in the dashboard)'
        if (-not $name) { $name = 'Owner' }
        Read-OwnerPassword $email $name | Out-Null
        try { & $admin create-owner --email $email --name $name }
        finally { Remove-Item Env:\TUBEFORGE_OWNER_PASSWORD -ErrorAction SilentlyContinue }
    }
    if ($LASTEXITCODE -ne 0) { throw 'creating the owner account failed' }
    Write-Check 'Owner account' 'OK' 'created'
}

function Invoke-ResetPassword {
    Set-TubeForgeEnvironment
    $email = Read-Host 'E-mail address of the account (yours, or a team member on this PC)'
    Read-OwnerPassword $email '' | Out-Null
    try { & (Join-Path $VenvScripts 'tubeforge-admin.exe') reset-password --email $email }
    finally { Remove-Item Env:\TUBEFORGE_OWNER_PASSWORD -ErrorAction SilentlyContinue }
    if ($LASTEXITCODE -ne 0) { throw 'password reset failed' }
}

function Copy-Guides {
    # Owner requests 2026-12-26 and 2026-12-27: the install guides in a folder on D:, kept current by
    # every setup and update (update runs setup), as two files: the Admin PC guide (C1, on the Admin PC
    # only) and the team member PC guide (C2). Plain text, so a double-click opens it in Notepad.
    $guides = [ordered]@{ 'TEAM_MEMBER_PC_GUIDE.md' = 'TubeForge - Team member PC guide (C2).txt' }
    $guides['TAILSCALE_SETUP_GUIDE.md'] = 'TubeForge - Tailscale and Team hub setup guide.txt'  # owner 2026-12-29
    if ((Get-Edition) -ne 'team') {
        $guides['ADMIN_PC_GUIDE.md'] = 'TubeForge - Admin PC guide (C1).txt'
        $guides['NEW_ADMIN_PC_GUIDE.md'] = 'TubeForge - New Admin PC guide (C3).txt'
        $guides['TEAM_TEST_T7.md'] = 'TubeForge - Team test (T7).txt'
    }
    # The older single guide's copy now points to the two files (it is overwritten, not left stale).
    if (Test-Path -LiteralPath (Join-Path $Paths.Guides 'TubeForge - New PC setup guide.txt')) {
        $guides['NEW_PC_SETUP_GUIDE.md'] = 'TubeForge - New PC setup guide.txt'
    }
    foreach ($name in $guides.Keys) {
        $source = Join-Path $AppDir "docs\$name"
        if (-not (Test-Path -LiteralPath $source)) { continue }
        $target = Join-Path $Paths.Guides $guides[$name]
        try {
            Copy-Item -LiteralPath $source -Destination $target -Force
            Write-Check 'Guide' 'OK' $target
        } catch {
            Write-Check 'Guide' 'WARN' "could not copy $name to $($Paths.Guides)"
        }
    }
    # Phase 16: the runbooks (docs\runbooks, README first, then 01-07) joined into one file, Admin PC only.
    $runbooks = Join-Path $AppDir 'docs\runbooks'
    if ((Get-Edition) -ne 'team' -and (Test-Path -LiteralPath $runbooks)) {
        $target = Join-Path $Paths.Guides 'TubeForge - What to do when something goes wrong.txt'
        $parts = @(Join-Path $runbooks 'README.md') + @(Get-ChildItem -LiteralPath $runbooks -Filter '0*.md' -File |
            Sort-Object Name | ForEach-Object { $_.FullName })
        try {
            $text = ($parts | ForEach-Object { Get-Content -LiteralPath $_ -Raw -Encoding UTF8 }) -join "`r`n`r`n"
            Set-Content -LiteralPath $target -Value $text -Encoding UTF8
            Write-Check 'Guide' 'OK' $target
        } catch {
            Write-Check 'Guide' 'WARN' "could not write the runbooks to $($Paths.Guides)"
        }
    }
}

function New-DesktopShortcut {
    $desktop = [Environment]::GetFolderPath('Desktop')
    $lnk = Join-Path $desktop 'TubeForge.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($lnk)
    $shortcut.TargetPath = 'powershell.exe'
    $shortcut.Arguments = ('-NoProfile -ExecutionPolicy Bypass -File "{0}" start' -f (Join-Path $PSScriptRoot 'tubeforge.ps1'))
    $shortcut.WorkingDirectory = $AppDir
    $shortcut.Save()
    Write-Check 'Desktop shortcut' 'OK' $lnk
}

# ---------------------------------------------------------------- start / stop / status
function Get-PidFile([string]$Name) { return Join-Path $Paths.Run "$Name.pid" }

function Get-RunningProcess([string]$Name) {
    $pidFile = Get-PidFile $Name
    if (-not (Test-Path -LiteralPath $pidFile)) { return $null }
    $procId = [int](Get-Content -LiteralPath $pidFile -Raw)
    $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if (-not $proc) { return $null }
    # A stale pid file can point at an unrelated program that got the same ID later: only
    # accept the TubeForge launcher we started.
    $expected = [IO.Path]::GetFileNameWithoutExtension(($Processes | Where-Object { $_.Name -eq $Name }).Exe)
    if ($proc.ProcessName -ne $expected) {
        Remove-Item -LiteralPath $pidFile -ErrorAction SilentlyContinue
        return $null
    }
    return $proc
}

# The .exe files in .venv\Scripts are small launchers that start the real Python
# process as a child (and that may start another). Memory and stop must cover the
# whole tree, not just the launcher pid we recorded.
# Only processes TubeForge itself starts (venv launchers, Python, uv). Anything else is never
# counted or stopped, even if Windows reused a process ID.
$TreeProcessNames = @('python.exe', 'pythonw.exe', 'uv.exe', 'tubeforge-api.exe', 'tubeforge-worker.exe', 'tubeforge-db.exe', 'tubeforge-hub.exe')

function Test-Optional($p) { return ($p.ContainsKey('Optional') -and $p.Optional) }

function Read-HubReason {
    # tubeforge-hub prints one line: why it is off, or where it listens.
    $log = Join-Path $Paths.Logs 'hub.log'
    if (-not (Test-Path -LiteralPath $log)) { return 'off' }
    $line = @(Get-Content -LiteralPath $log -ErrorAction SilentlyContinue | Where-Object { $_ -match 'Team hub|Tailscale|Admin PC' } | Select-Object -First 1)
    if ($line.Count -gt 0) { return [string]$line[0] }
    return 'off'
}

function Get-ProcessTreeIds([int]$RootId) {
    $all = @(Get-CimInstance Win32_Process -Property ProcessId, ParentProcessId, CreationDate, Name)
    $byId = @{}
    foreach ($p in $all) { $byId[[int]$p.ProcessId] = $p }
    $ids = New-Object System.Collections.Generic.List[int]
    if (-not $byId.ContainsKey($RootId)) { return , $ids.ToArray() }
    $ids.Add($RootId)
    for ($i = 0; $i -lt $ids.Count; $i++) {
        $parent = $byId[$ids[$i]]
        foreach ($child in $all) {
            $childId = [int]$child.ProcessId
            # Windows reuses process IDs: a process whose original parent has exited can carry a
            # ParentProcessId that now belongs to one of ours. A real child starts after its parent.
            if ($child.ParentProcessId -eq $ids[$i] -and
                -not $ids.Contains($childId) -and
                $child.CreationDate -ge $parent.CreationDate -and
                $TreeProcessNames -contains $child.Name.ToLowerInvariant()) {
                $ids.Add($childId)
            }
        }
    }
    return , $ids.ToArray()
}

function Get-ProcessTreeMemoryMB([int]$RootId) {
    $total = 0
    foreach ($id in (Get-ProcessTreeIds $RootId)) {
        $proc = Get-Process -Id $id -ErrorAction SilentlyContinue
        if ($proc) { $total += $proc.WorkingSet64 }
    }
    return [math]::Round($total / 1MB)
}

function Invoke-Start {
    New-Item -ItemType Directory -Force -Path $Paths.Run, $Paths.Logs | Out-Null
    Set-TubeForgeEnvironment
    # Without its database TubeForge only shows "backend is not responding": repair that first.
    if (-not (Test-DatabasePort)) { Invoke-RepairDb | Out-Null }
    foreach ($p in $Processes) {
        if ((Test-Optional $p) -and (Get-Edition) -ne 'admin') { continue }
        if (Get-RunningProcess $p.Name) { Write-Check $p.Name 'OK' 'already running'; continue }
        $exe = Join-Path $VenvScripts $p.Exe
        if ((Test-Optional $p) -and -not (Test-Path -LiteralPath $exe)) { continue }
        if (-not (Test-Path -LiteralPath $exe)) { throw "$exe not found - run 'tubeforge.ps1 setup' first" }
        $startArgs = @{
            FilePath               = $exe
            WorkingDirectory       = $AppDir
            RedirectStandardOutput = (Join-Path $Paths.Logs "$($p.Name).log")
            RedirectStandardError  = (Join-Path $Paths.Logs "$($p.Name).err.log")
            WindowStyle            = 'Hidden'
            PassThru               = $true
        }
        if ($p.Args.Count -gt 0) { $startArgs.ArgumentList = $p.Args }
        $proc = Start-Process @startArgs
        Set-Content -LiteralPath (Get-PidFile $p.Name) -Value $proc.Id -Encoding ASCII
        $note = ''
        if ($p.Name -eq 'worker-heavy') {
            # Phase 15 step E: renders, voices and the quality check run in this worker. Below-normal
            # priority (FFmpeg and the voice programs it starts inherit it) keeps the PC responsive
            # while a video renders; with nothing else running, a render is as fast as before.
            try { $proc.PriorityClass = [Diagnostics.ProcessPriorityClass]::BelowNormal; $note = ', below-normal priority' }
            catch { $note = '' }
        }
        if (Test-Optional $p) {
            Start-Sleep -Seconds 3
            if ($proc.HasExited) {
                Remove-Item -LiteralPath (Get-PidFile $p.Name) -ErrorAction SilentlyContinue
                Write-Check 'Team hub' 'INFO' (Read-HubReason)
                continue
            }
        }
        Write-Check $p.Name 'OK' "started (pid $($proc.Id)$note)"
    }
    $url = "http://127.0.0.1:$Port"
    for ($i = 0; $i -lt 30; $i++) {
        try { Invoke-RestMethod -Uri "$url/healthz" -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep -Seconds 1 }
    }
    Invoke-Status | Out-Null
    if (-not $NoBrowser -and -not $NonInteractive) { Start-Process $url }
}

function Invoke-Stop {
    foreach ($p in $Processes) {
        $proc = Get-RunningProcess $p.Name
        if ($proc) {
            # Children first, then the launcher, so nothing is left orphaned.
            $treeIds = Get-ProcessTreeIds $proc.Id
            [array]::Reverse($treeIds)
            foreach ($id in $treeIds) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
            Write-Check $p.Name 'OK' "stopped (pid $($proc.Id))"
        } else {
            Write-Check $p.Name 'INFO' 'not running'
        }
        Remove-Item -LiteralPath (Get-PidFile $p.Name) -ErrorAction SilentlyContinue
    }
}

function Get-AppVersion {
    # The installed version: the commit and its date (git installs only).
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { return 'unknown (git not installed)' }
    if (-not (Test-Path -LiteralPath (Join-Path $AppDir '.git'))) { return 'unknown (not installed with git)' }
    $line = & git -C $AppDir log -1 '--format=%h from %cd' '--date=format:%Y-%m-%d %H:%M'
    if ($LASTEXITCODE -ne 0 -or -not $line) { return 'unknown' }
    return [string]$line
}

function Invoke-Update {
    # One step for the owner (2026-11-30: "not updated yet, new sites not showing"): stop TubeForge,
    # download the newest version, run setup and start again, and say plainly what changed.
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        throw 'git is not installed. Install Git for Windows (https://git-scm.com), then run update again.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $AppDir '.git'))) {
        throw "$AppDir was not installed with git, so it cannot update itself. Rename that folder and run get-tubeforge.ps1 again."
    }
    Write-Check 'Installed version' 'INFO' (Get-AppVersion)
    # Download first, while TubeForge keeps running (owner report 2026-12-13: a short internet
    # drop stopped TubeForge and left it off). Three tries, 10 s apart; TubeForge is only
    # stopped once the new version is on this PC.
    $fetched = $false
    foreach ($try in 1..3) {
        & git -C $AppDir fetch origin $Branch
        if ($LASTEXITCODE -eq 0) { $fetched = $true; break }
        if ($try -lt 3) {
            Write-Check 'Download' 'WARN' "try $try of 3 failed (no connection to github.com?) - trying again in 10 seconds"
            Start-Sleep -Seconds 10
        }
    }
    if (-not $fetched) {
        Write-Check 'Download' 'FAIL' 'could not reach github.com - nothing was changed, TubeForge was not stopped'
        throw 'Could not download the update. Check that this PC is online (open https://github.com in the browser), then run update again.'
    }
    Write-Check 'Download' 'OK' 'newest version downloaded'
    $wasRunning = @($Processes | Where-Object { Get-RunningProcess $_.Name }).Count -gt 0
    if ($wasRunning) {
        Write-Check 'TubeForge' 'INFO' 'running - stopping it for the update'
        Invoke-Stop
        Start-Sleep -Seconds 2
    }
    $before = [string](& git -C $AppDir rev-parse HEAD)
    # Files changed inside the app folder (by hand or by a tool) would stop git from updating.
    # Put them aside safely instead of failing; they can be brought back with "git stash pop".
    $changed = @(& git -C $AppDir status --porcelain --untracked-files=no)
    if ($changed.Count -gt 0) {
        $label = "tubeforge-update $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
        & git -C $AppDir stash push -m $label
        if ($LASTEXITCODE -ne 0) { throw 'Changed files in the app folder could not be put aside (git stash failed).' }
        Write-Check 'Changed files' 'WARN' "$($changed.Count) changed file(s) in the app folder put aside safely (git stash '$label')"
    }
    & git -C $AppDir checkout $Branch
    if ($LASTEXITCODE -ne 0) { throw "git could not switch to $Branch." }
    & git -C $AppDir merge --ff-only "origin/$Branch"
    if ($LASTEXITCODE -ne 0) { throw 'The app folder has its own changes, so it cannot be updated automatically. Rename the folder and run get-tubeforge.ps1 again.' }
    $after = [string](& git -C $AppDir rev-parse HEAD)
    if ($before.Trim() -eq $after.Trim()) {
        Write-Check 'Update' 'OK' "already the newest version ($(Get-AppVersion))"
    } else {
        Write-Check 'Update' 'OK' "updated to $(Get-AppVersion)"
    }
    # Run setup and start with the NEW script, so changes to this script apply at once.
    $newScript = Join-Path $AppDir 'infra\windows\tubeforge.ps1'
    $pass = @('-InstallRoot', $InstallRoot, '-Port', $Port)
    if ($NonInteractive) { $pass += '-NonInteractive' }
    if ($NoBrowser) { $pass += '-NoBrowser' }
    & powershell -NoProfile -ExecutionPolicy Bypass -File $newScript setup @pass
    if ($LASTEXITCODE -ne 0) { throw 'setup failed - see the messages above.' }
    & powershell -NoProfile -ExecutionPolicy Bypass -File $newScript start @pass
    $head = Get-HeadCommit
    if (-not $head -or (Get-DashboardVersion) -eq $head) {
        Write-Host 'Update finished. Reload the page in the browser (F5) to see the new version.' -ForegroundColor Green
    } else {
        Write-Host 'Update finished, BUT the web pages are still the old version (see the red line above).' -ForegroundColor Red
        Write-Host 'Copy everything this window shows and send it, so the cause can be fixed.' -ForegroundColor Red
    }
}

function Invoke-Status {
    Write-Check 'Version' 'INFO' (Get-AppVersion)
    $allUp = $true
    if (-not (Test-DashboardCurrent)) { $allUp = $false }
    $totalMb = 0
    foreach ($p in $Processes) {
        $proc = Get-RunningProcess $p.Name
        if ($proc) {
            $mb = Get-ProcessTreeMemoryMB $proc.Id
            $totalMb += $mb
            Write-Check $p.Name 'OK' "running (pid $($proc.Id), $mb MB incl. child processes)"
        } elseif (Test-Optional $p) {
            if ((Get-Edition) -eq 'admin') { Write-Check 'Team hub' 'INFO' (Read-HubReason) }
        } else { Write-Check $p.Name 'WARN' 'not running'; $allUp = $false }
    }
    if (Test-DatabasePort) { Write-Check 'Database' 'OK' 'answers on 127.0.0.1:5432' }
    else { Write-Check 'Database' 'WARN' 'not answering - the dashboard says "backend is not responding"; run: tubeforge.ps1 repair-db'; $allUp = $false }
    if ($totalMb -gt 0) { Write-Check 'TubeForge memory' 'INFO' "$totalMb MB total (PostgreSQL not included; target <= 1.5 GB with it)" }
    try {
        $ready = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/readyz" -TimeoutSec 3
        Write-Check 'Readiness' 'OK' $ready.status
    } catch {
        Write-Check 'Readiness' 'WARN' 'API not ready (see data\logs)'
        $allUp = $false
    }
    Show-NextSteps
    if ($allUp) { return 0 } else { return 1 }
}

# What needs the owner now (owner request 2027-01-01): read-only, from TubeForge's own data.
# Each line says what to do and where in the dashboard; 'status' stays a look, it changes nothing.
function Show-NextSteps {
    Write-Host ''
    Write-Host 'What needs you' -ForegroundColor Cyan
    if (-not (Test-DatabasePort)) {
        Write-Check 'Next step' 'WARN' 'start the database first: tubeforge.ps1 repair-db'
        return
    }
    $admin = Join-Path $VenvScripts 'tubeforge-admin.exe'
    if (-not (Test-Path -LiteralPath $admin)) { Write-Check 'Next step' 'WARN' 'run: tubeforge.ps1 setup'; return }
    # Windows PowerShell turns any line on stderr into a stopping error under 'Stop', and status then
    # ended silently after the heading (owner 2027-01-02). Read with 'Continue' and show the error.
    $ErrorActionPreference = 'Continue'
    Set-TubeForgeEnvironment
    $env:PYTHONIOENCODING = 'utf-8:replace'
    $output = @(& $admin next-steps 2>&1)
    $code = $LASTEXITCODE
    $lines = @($output | Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] })
    $errors = @($output | Where-Object { $_ -is [System.Management.Automation.ErrorRecord] } |
        ForEach-Object { "$_".Trim() } | Where-Object { $_ })
    if ($code -gt 1 -or $lines.Count -eq 0) {
        $why = if ($errors.Count -gt 0) { $errors[-1] } else { 'no answer' }
        Write-Check 'Next step' 'WARN' "could not read the list: $why (paste this line to support)"
        return
    }
    foreach ($line in $lines) {
        $parts = "$line" -split "`t", 2
        if ($parts.Count -lt 2) { continue }
        $state = switch ($parts[0]) { 'CRITICAL' { 'FAIL' } 'WARN' { 'WARN' } 'TODO' { 'INFO' } default { 'OK' } }
        Write-Check 'Next step' $state $parts[1]
    }
}

# One video's stage, last moves, renders and background jobs (owner report 2027-01-02: "stuck").
# Read-only; paste the lines to support.
function Invoke-VideoReport {
    if (-not (Test-DatabasePort)) { Write-Check 'Video report' 'FAIL' 'start the database first: tubeforge.ps1 repair-db'; return 1 }
    # Invoke-Admin: Out-Host, so the lines show (a program's output would become the return value).
    Invoke-Admin @('video-report', '--title', $Title)
    return $LASTEXITCODE
}

# Each AI agent: on/off, last run, results in the last 7 days and the last error (2027-01-02). Read-only.
function Invoke-AgentReport {
    if (-not (Test-DatabasePort)) { Write-Check 'Agent report' 'FAIL' 'start the database first: tubeforge.ps1 repair-db'; return 1 }
    # Invoke-Admin: Out-Host, so the lines show (a program's output would become the return value).
    Invoke-Admin @('agent-report')
    return $LASTEXITCODE
}

function Invoke-InstallTailscale {
    # T4 (ADR-0055): Tailscale's free Personal plan joins the Admin PC and team member PCs in a private
    # network. Never a paid plan. TubeForge only installs it; you sign in yourself.
    $ts = Get-Command tailscale.exe -ErrorAction SilentlyContinue
    if (-not $ts -and (Test-Path -LiteralPath 'C:\Program Files\Tailscale\tailscale.exe')) { $ts = 'C:\Program Files\Tailscale\tailscale.exe' }
    if ($ts) {
        Write-Check 'Tailscale' 'OK' 'already installed'
    } else {
        if (-not $NonInteractive) {
            $answer = Read-Host 'Install Tailscale (free, about 30 MB) with winget now? [Y/N]'
            if ($answer -notmatch '^[Yy]') { Write-Check 'Tailscale' 'INFO' 'not installed (you said no)'; return 0 }
        }
        if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
            Write-Check 'Tailscale' 'FAIL' 'winget is missing: install "App Installer" from the Microsoft Store, then try again'
            return 1
        }
        & winget.exe install --id Tailscale.Tailscale -e --accept-package-agreements --accept-source-agreements | Out-Host
        if ($LASTEXITCODE -ne 0) { Write-Check 'Tailscale' 'FAIL' 'winget could not install it; see the lines above'; return 1 }
        Write-Check 'Tailscale' 'OK' 'installed'
    }
    Write-Host 'Next: open Tailscale from the Start menu (or the icon next to the clock) and sign in with your free account.'
    if ((Get-Edition) -eq 'admin') {
        Write-Host 'Then run: tubeforge.ps1 hub-firewall, and in the dashboard Settings > Team hub press "Turn the hub on".'
    } else {
        Write-Host "Then sign in with the Tailscale account your Admin shared with you, and type your Admin's hub address on the TubeForge screen."
    }
    return 0
}

function Invoke-HubFirewall {
    # T4: Windows Firewall lets in port 8766 only from Tailscale addresses (100.64.0.0/10 and
    # fd7a:115c:a1e0::/48), only on the Tailscale network adapter. The dashboard (8765) stays closed.
    if ((Get-Edition) -ne 'admin') { Write-Check 'Hub firewall' 'INFO' 'only the Admin PC runs the Team hub'; return 0 }
    $rule = 'TubeForge Team hub (Tailscale only)'
    $cmd = "Remove-NetFirewallRule -DisplayName '$rule' -ErrorAction SilentlyContinue; " +
        "New-NetFirewallRule -DisplayName '$rule' -Direction Inbound -Action Allow -Protocol TCP -LocalPort $HubPort " +
        "-InterfaceAlias 'Tailscale' -RemoteAddress @('100.64.0.0/10','fd7a:115c:a1e0::/48') -Profile Any | Out-Null"
    Write-Host 'Windows asks you to allow this change (administrator rights).'
    if (Invoke-Elevated $cmd) {
        Write-Check 'Hub firewall' 'OK' "port $HubPort open to Tailscale only"
        return 0
    }
    Write-Check 'Hub firewall' 'FAIL' 'not changed (was the Windows question answered with Yes? Is Tailscale installed?)'
    return 1
}

function Invoke-InstallVoiceClone {
    # Owner report 2026-12-26: My voice stayed "Checking..." because these tools were never installed.
    # OpenVoice V2 + local speech-to-text (ADR-0019), sha256-checked, in data\tools and data\models.
    Set-TubeForgeEnvironment
    Write-Host 'Installing your own-voice clone tools (about 1.5 GB; this can take a while).'
    & (Join-Path $VenvScripts 'tubeforge-admin.exe') fetch-voices --clone | Out-Host
    if ($LASTEXITCODE -ne 0) {
        Write-Check 'Voice clone' 'WARN' 'not installed; check the internet connection and run this again'
        return 1
    }
    Write-Check 'Voice clone' 'OK' 'installed'
    Write-Host 'Next: open Voiceover Studio > My voice and press "Record the consent again" (no restart needed).'
    return 0
}

function Invoke-Benchmark {
    # Phase 9 step F: time a 2-minute sample render, the quality check and a voice on this PC.
    Set-TubeForgeEnvironment
    Write-Host 'Benchmark: renders a 2-minute sample video (a few minutes; TubeForge can keep running).'
    # Out-Host: without it the printed table becomes this function's return value and is never shown.
    & (Join-Path $VenvScripts 'tubeforge-admin.exe') benchmark | Out-Host
    return $LASTEXITCODE
}

# ---------------------------------------------------------------- backup / restore (Phase 15 step A)
function Invoke-PcCode {
    Set-TubeForgeEnvironment
    & (Join-Path $VenvScripts 'tubeforge-admin.exe') pc-code
    return $LASTEXITCODE
}

function Invoke-Admin([string[]]$AdminArgs) {
    # Out-Host: a program's output inside a function would otherwise become its return value and never
    # show. The passphrase is typed into the console directly (hidden); questions end with a new line.
    Set-TubeForgeEnvironment
    $env:PYTHONUNBUFFERED = '1'
    $psql = Find-Psql
    if ($psql) { $env:TUBEFORGE_PG_BIN = Split-Path -Parent $psql }  # pg_dump / pg_restore next to psql
    & (Join-Path $VenvScripts 'tubeforge-admin.exe') @AdminArgs | Out-Host
}

function Invoke-Backup {
    Write-Host 'Backup: the whole database into data\backups (TubeForge can keep running).'
    Invoke-Admin @('backup')
    return $LASTEXITCODE
}

function Invoke-ExportKey {
    Write-Host 'Key file: your master key, locked with a passphrase you choose (at least 12 characters).'
    Write-Host 'Save it to a USB stick (-Out E:\tubeforge.tfkey) and keep the passphrase somewhere safe.'
    $adminArgs = @('export-key')
    if ($Out) { $adminArgs += @('--out', $Out) }
    Invoke-Admin $adminArgs
    return $LASTEXITCODE
}

function Invoke-RestoreTest {
    Write-Host 'Restore test: restores a backup into a test database, opens the saved secrets, then removes it.'
    $adminArgs = @('restore-test')
    if ($File) { $adminArgs += @('--file', $File) }
    if ($KeyFile) { $adminArgs += @('--key-file', $KeyFile) }
    Invoke-Admin $adminArgs
    return $LASTEXITCODE
}

function Invoke-MoveOut {
    # Owner request 2026-12-26 ("easy shifting to another PC"): on the OLD PC, one command fills a folder
    # (a USB stick) with a fresh backup that passed its restore test, the key file and the media folder.
    if (-not $Out) { throw 'move-out needs -Out "<folder>", for example -Out "E:\TubeForge move"' }
    Write-Host "Moving to a new PC: everything TubeForge needs goes into $Out" -ForegroundColor Cyan
    Write-Host 'You choose a passphrase for the key file (at least 12 characters). Write it on paper.'
    Invoke-Admin @('move-out', '--out', $Out)
    return $LASTEXITCODE
}

function Invoke-Restore {
    # Stop -> back up the current database -> restore -> put the key file's key in Credential Manager
    # -> database upgrade -> start. If the restore fails, TubeForge stays stopped and nothing else changes.
    if (-not $File) { throw 'restore needs -File "<backup .dump>" (and -KeyFile "<key file>" on a new PC)' }
    if (-not (Test-Path -LiteralPath $File)) { throw "backup file not found: $File" }
    Invoke-Stop
    $adminArgs = @('restore', '--file', $File)
    if ($KeyFile) { $adminArgs += @('--key-file', $KeyFile) }
    if ($NonInteractive) { $adminArgs += '--yes' }  # CI: the passphrase comes from TUBEFORGE_KEY_PASSPHRASE
    Invoke-Admin $adminArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Check 'Restore' 'FAIL' 'see the lines above; TubeForge is stopped (start it with: tubeforge.ps1 start)'
        return 1
    }
    & (Join-Path $VenvScripts 'tubeforge-db.exe') upgrade | Out-Host
    if ($LASTEXITCODE -ne 0) { Write-Check 'Database schema' 'FAIL' 'upgrade after restore failed'; return 1 }
    Write-Check 'Database schema' 'OK' 'up to date'
    Invoke-Start
    return 0
}

# ---------------------------------------------------------------- main
switch ($Command) {
    'doctor' { exit (Invoke-Doctor) }
    'setup'  { Invoke-Setup; exit 0 }
    'reset-password' { Invoke-ResetPassword; exit 0 }
    'start'  { Invoke-Start; exit 0 }
    'stop'   { Invoke-Stop; exit 0 }
    'status' { exit (Invoke-Status) }
    'update' { Invoke-Update; exit 0 }
    'benchmark' { exit (Invoke-Benchmark) }
    'backup' { exit (Invoke-Backup) }
    'export-key' { exit (Invoke-ExportKey) }
    'restore-test' { exit (Invoke-RestoreTest) }
    'restore' { exit (Invoke-Restore) }
    'allow-restore-test' { exit (Invoke-AllowRestoreTest) }
    'db-local-only' { exit (Invoke-DbLocalOnly) }
    'install-voice-clone' { exit (Invoke-InstallVoiceClone) }
    'move-out' { exit (Invoke-MoveOut) }
    'repair-db' { exit (Invoke-RepairDb) }
    'pc-code' { exit (Invoke-PcCode) }
    'install-tailscale' { exit (Invoke-InstallTailscale) }
    'hub-firewall' { exit (Invoke-HubFirewall) }
    'video-report' { exit (Invoke-VideoReport) }
    'agent-report' { exit (Invoke-AgentReport) }
}
