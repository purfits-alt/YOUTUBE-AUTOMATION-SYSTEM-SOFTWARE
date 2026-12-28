<#
.SYNOPSIS
  One-click TubeForge installer for a new PC or laptop (owner request 2026-12-26).

.DESCRIPTION
  Does the whole install guide in one run (ADMIN_PC_GUIDE for the owner's Admin PC, C1;
  TEAM_MEMBER_PC_GUIDE for a team member PC, C2), in order, and asks before every install:
    Step A  check this PC, then install the free programs TubeForge needs, one at a time:
            Git, uv (runs Python), Node.js LTS (builds the pages), PostgreSQL 16 (the database).
            You answer Y for each one, and Windows asks you to allow it (click Yes).
    Step B  download TubeForge, check the PC (doctor), run setup (voices, FFmpeg, the AI model,
            the pages), make the database answer this PC only, start TubeForge.
    Step C  TEAM MEMBER PC (new users, guide PART D): the Team edition, with no Admin panel. The
                 dashboard shows this PC's code; the Admin sends the licence for your Gmail and role.
            ADMIN PC (the owner only, guide PART C1): move from your old PC: restore the backup,
                 key file and media from the folder "tubeforge.ps1 move-out" filled (a USB stick).
  Programs that are already installed are not installed again. Nothing is paid; no credit card.
  Run it again at any time: it skips what is done and continues where it stopped.

  Only the owner's PC is an Admin PC (owner decision 2026-12-27, ADR-0055): an Admin PC opens
  only with the owner's Admin key, which comes back with the owner's backup and USB key file.

.EXAMPLE
  cd $env:USERPROFILE\Downloads
  curl.exe -L -o install-tubeforge.ps1 https://raw.githubusercontent.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/main/infra/windows/install-tubeforge.ps1
  powershell -ExecutionPolicy Bypass -File .\install-tubeforge.ps1
#>
[CmdletBinding()]
param(
    [string]$InstallRoot = 'D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE',
    [string]$Branch = 'main',
    [string]$Repository = 'purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE',

    # Leave these empty to be asked (checked below: Windows PowerShell 5.1 refuses an empty allowed value,
    # which broke every parameter). admin = the owner's own PC; team = a team member's PC.
    [string]$Role = '',
    # new = brand-new TubeForge (C2); move = bring your old TubeForge back (C1).
    [string]$Mode = '',
    # move: the folder "tubeforge.ps1 move-out" filled on the old PC (for example E:\TubeForge move).
    [string]$MoveFrom = '',

    # CI / unattended: answer Y to every install question.
    [switch]$Yes,
    # CI / unattended: never ask anything; passwords come from the same environment variables
    # tubeforge.ps1 -NonInteractive reads (TUBEFORGE_PG_SUPERUSER_PASSWORD, TUBEFORGE_OWNER_*,
    # TUBEFORGE_KEY_PASSPHRASE).
    [switch]$NonInteractive
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$AppDir = Join-Path $InstallRoot 'app'
$Manager = Join-Path $AppDir 'infra\windows\tubeforge.ps1'
$PgDataDir = Join-Path $InstallRoot 'pgdata'

function Write-Check([string]$Name, [string]$Level, [string]$Detail) {
    $color = @{ OK = 'Green'; WARN = 'Yellow'; FAIL = 'Red'; INFO = 'Cyan' }[$Level]
    Write-Host ('[{0,-4}] {1,-28} {2}' -f $Level, $Name, $Detail) -ForegroundColor $color
}

$script:Installing = ''
$script:SetPgPassword = $false

function Write-Step([string]$Code, [string]$Title) {
    # Owner request 2026-12-26: say at every step which PC this is (Admin, new or moved, or team member).
    Write-Host ''
    Write-Host ('==== STEP {0} - {1}' -f $Code, $Title) -ForegroundColor Cyan
    if ($script:Installing) { Write-Host "     Installing: $script:Installing" -ForegroundColor DarkCyan }
}

function Stop-Installer([string]$Message) {
    Write-Check 'Installer' 'FAIL' $Message
    Write-Host 'Fix that, then run the installer again: it continues where it stopped.' -ForegroundColor Yellow
    exit 1
}

function Confirm-Step([string]$Question) {
    # Every install is asked for, one at a time (owner request: "accept/allow one by one").
    if ($Yes -or $NonInteractive) { Write-Host "$Question Y (automatic)"; return $true }
    while ($true) {
        $answer = Read-Host "$Question (Y/N)"
        if ($answer -match '^[yY]') { return $true }
        if ($answer -match '^[nN]') { return $false }
        Write-Host 'Type Y for yes or N for no, then press Enter.'
    }
}

function Read-Choice([string]$Question, [string[]]$Options) {
    # Returns 1, 2, ... for the option chosen.
    Write-Host $Question -ForegroundColor Cyan
    for ($i = 0; $i -lt $Options.Count; $i++) { Write-Host ('  {0} = {1}' -f ($i + 1), $Options[$i]) }
    while ($true) {
        $answer = (Read-Host 'Type the number and press Enter').Trim()
        $n = 0
        if ([int]::TryParse($answer, [ref]$n) -and $n -ge 1 -and $n -le $Options.Count) { return $n }
    }
}

function Update-PathFromWindows {
    # A program installed a moment ago is on the PATH of NEW windows only; read it again here.
    # Adds the new entries; keeps everything this window already had.
    $have = @($env:Path -split ';' | Where-Object { $_ })
    foreach ($scope in @('Machine', 'User')) {
        foreach ($entry in @(([string][Environment]::GetEnvironmentVariable('Path', $scope)) -split ';' | Where-Object { $_ })) {
            if ($have -notcontains $entry) { $have += $entry }
        }
    }
    $env:Path = $have -join ';'
}

function Assert-Winget {
    # Needed only when a program is missing (a PC that has them all never uses winget).
    if (Get-Command winget -ErrorAction SilentlyContinue) { return }
    Write-Host 'winget is part of "App Installer". Microsoft Store opens: install or update App Installer.'
    if (-not $NonInteractive) { Start-Process 'ms-windows-store://pdp/?ProductId=9NBLGGH4NNS1' }
    Stop-Installer 'winget (App Installer) is missing.'
}

function Find-Psql {
    $cmd = Get-Command psql -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = Get-ChildItem 'C:\Program Files\PostgreSQL\*\bin\psql.exe' -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending
    if ($candidates) { return $candidates[0].FullName }
    return $null
}

function Install-Program([string]$Name, [string]$Command, [string]$WingetId, [string]$Why) {
    $found = Get-Command $Command -ErrorAction SilentlyContinue
    if ($found) { Write-Check $Name 'OK' "already installed ($($found.Source))"; return }
    Write-Host "$Name is needed: $Why. Free, installed by winget (Microsoft's app installer)."
    if (-not (Confirm-Step "Install $Name now? Windows may ask you to allow it: click Yes.")) {
        Stop-Installer "$Name is needed. Nothing else was changed."
    }
    Assert-Winget
    & winget install --id $WingetId -e --accept-package-agreements --accept-source-agreements
    Update-PathFromWindows
    if (-not (Get-Command $Command -ErrorAction SilentlyContinue)) {
        Stop-Installer "$Name did not install (winget exit $LASTEXITCODE). Close this window, open a NEW PowerShell window and run the installer again."
    }
    Write-Check $Name 'OK' 'installed'
}

function Install-Postgres {
    $psql = Find-Psql
    if ($psql) { Write-Check 'PostgreSQL' 'OK' "already installed ($psql)"; return }
    Write-Host 'PostgreSQL 16 is needed: it is the database that keeps your channels, videos and settings.'
    Write-Host 'Its own installer opens. Choose exactly these, and click Next for everything else:' -ForegroundColor Yellow
    Write-Host "  - Data Directory:  $PgDataDir"
    Write-Host '  - Password:        choose one for the "postgres" user and WRITE IT DOWN (this installer asks for it next)'
    Write-Host '  - Port:            5432'
    Write-Host '  - Stack Builder:   untick it at the end (not needed)'
    if (-not (Confirm-Step 'Install PostgreSQL 16 now? Windows asks you to allow it: click Yes.')) {
        Stop-Installer 'PostgreSQL is needed. Nothing else was changed.'
    }
    Assert-Winget
    # --interactive: the password is typed into PostgreSQL's own window, so it is never on a command line
    # or in winget's log.
    & winget install --id PostgreSQL.PostgreSQL.16 -e --interactive --accept-package-agreements --accept-source-agreements
    Update-PathFromWindows
    if (-not (Find-Psql)) {
        Write-Host 'If winget could not install it: open https://www.postgresql.org/download/windows/ in Edge,'
        Write-Host 'download the 16.x installer (EDB), run it with the choices above, then run this installer again.'
        Stop-Installer 'PostgreSQL is not installed yet.'
    }
    Write-Check 'PostgreSQL' 'OK' 'installed'
}

function Read-PostgresPassword {
    # Asked once and checked here; setup, the restore and db-local-only use it from this window only
    # (an environment variable of this run, removed at the end). It is never written to a file.
    $psql = Find-Psql
    $super = @('-w', '-h', '127.0.0.1', '-p', '5432', '-U', 'postgres', '-tA', '-c', 'SELECT 1')
    if ($NonInteractive) {
        if (-not $env:TUBEFORGE_PG_SUPERUSER_PASSWORD) { Stop-Installer 'TUBEFORGE_PG_SUPERUSER_PASSWORD is needed with -NonInteractive' }
        return
    }
    for ($attempt = 1; $attempt -le 5; $attempt++) {
        $secure = Read-Host 'The "postgres" password you chose in the PostgreSQL installer (a star shows per character; paste with right-click or Ctrl+V)' -AsSecureString
        $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
        if (-not $plain) { continue }
        $env:PGPASSWORD = $plain
        $ErrorActionPreference = 'Continue'  # a refused login prints on stderr; judge by the exit code
        & $psql @super *> $null
        $ok = ($LASTEXITCODE -eq 0)
        $ErrorActionPreference = 'Stop'
        Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
        if ($ok) {
            $env:TUBEFORGE_PG_SUPERUSER_PASSWORD = $plain
            $script:SetPgPassword = $true  # removed again at the end (only what this installer set)
            $plain = $null
            Write-Check 'PostgreSQL password' 'OK' 'accepted'
            return
        }
        Write-Check 'PostgreSQL password' 'WARN' "not accepted (attempt $attempt of 5). Caps Lock off?"
    }
    Stop-Installer 'The "postgres" password was not accepted. If you lost it, uninstall PostgreSQL 16 and install it again.'
}

function Invoke-Manager([string]$Command, [hashtable]$More = @{}) {
    # In this window (not a new one), so its questions and messages show here. Named settings go in a
    # hashtable: Windows PowerShell 5.1 passes '-InstallRoot' inside a word list as a plain word (CI).
    $named = @{ InstallRoot = $InstallRoot }
    foreach ($k in $More.Keys) { $named[$k] = $More[$k] }
    if ($NonInteractive) { $named['NonInteractive'] = $true }
    # Out-Host: shown as it happens, and not mixed into this function's return value.
    & $Manager $Command @named | Out-Host
    return $LASTEXITCODE
}

function Find-MoveFolder {
    $folder = $MoveFrom
    while ($true) {
        if (-not $folder) {
            if ($NonInteractive) { Stop-Installer 'Use -MoveFrom "<folder>" with -Mode move' }
            Write-Host 'Plug in the USB stick or drive with the folder that "move-out" filled on the old PC.'
            $folder = (Read-Host 'That folder (for example E:\TubeForge move)').Trim().Trim('"')
        }
        $dump = Get-ChildItem -LiteralPath $folder -Filter 'db-*.dump' -File -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        $key = Get-ChildItem -LiteralPath $folder -Filter '*.tfkey' -File -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($dump -and $key) {
            Write-Check 'Backup' 'OK' $dump.FullName
            Write-Check 'Key file' 'OK' $key.FullName
            $media = Join-Path $folder 'media'
            if (Test-Path -LiteralPath $media) { Write-Check 'Media folder' 'OK' $media }
            else { Write-Check 'Media folder' 'WARN' 'not in this folder: videos and pictures stay on the old PC' }
            return @{ Dump = $dump.FullName; Key = $key.FullName; Media = $media }
        }
        Write-Check 'Move folder' 'WARN' "no db-....dump and .tfkey file in '$folder'"
        if ($NonInteractive) { Stop-Installer 'the move folder has no backup and key file' }
        $folder = ''
    }
}

# ======================================================================== main
Write-Host 'TUBEFORGE INSTALLER - everything in order; you allow each install one by one.' -ForegroundColor Cyan
Write-Host "Install folder: $InstallRoot   (free; about 45-60 minutes, mostly downloads)"

try {
    # ------------------------------------------------------------ A1: this PC
    Write-Step 'A1' 'Check this PC'
    $build = [Environment]::OSVersion.Version.Build
    if ($build -ge 19045) { Write-Check 'Windows' 'OK' "build $build" }
    else { Write-Check 'Windows' 'WARN' "build $build - Windows 10 22H2 (19045) or Windows 11 is recommended" }
    $ramGb = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
    if ($ramGb -ge 8) { Write-Check 'Memory' 'OK' "$ramGb GB" } else { Write-Check 'Memory' 'WARN' "$ramGb GB - 8 GB is recommended" }
    $drive = Split-Path -Qualifier $InstallRoot
    if (-not (Test-Path -LiteralPath "$drive\")) {
        Stop-Installer "this PC has no $drive drive. Run the installer with -InstallRoot 'C:\YOUTUBE AUTOMATION SYSTEM SOFTWARE'"
    }
    $freeGb = [math]::Round((Get-PSDrive -Name $drive.TrimEnd(':')).Free / 1GB)
    if ($freeGb -ge 60) { Write-Check "Free space on $drive" 'OK' "$freeGb GB" }
    else { Write-Check "Free space on $drive" 'WARN' "$freeGb GB - 60 GB is recommended" }

    # ------------------------------------------------------------ who and how
    if ($Role -notin @('', 'admin', 'team', 'newadmin')) { Stop-Installer "-Role is admin, team or newadmin (not '$Role')" }
    if ($Mode -notin @('', 'new', 'move')) { Stop-Installer "-Mode is new or move (not '$Mode')" }
    if (-not $Role) {
        # Owner decision 2026-12-27: new people get a team member PC; the only Admin choice is the
        # owner moving their own Admin PC (it needs the owner's backup and USB key file).
        # D-18: a NEW, separate Admin PC (white label or a second business) opens with an Admin licence.
        $pick = Read-Choice 'Which PC is this?' @(
            'TEAM MEMBER PC - Editor, Author or Subscriber/Worker: opens with a licence from your Admin (guide PART D)',
            'ADMIN PC (the owner only), moving from my OLD PC - needs my backup folder and USB key file (guide PART C1)',
            'NEW ADMIN PC (white label or a second business) - opens with an Admin licence from the owner (C3 guide)')
        $Role = @('team', 'admin', 'newadmin')[$pick - 1]
        $Mode = @('new', 'move', 'new')[$pick - 1]
    }
    if ($Role -in @('team', 'newadmin')) { $Mode = 'new' }
    if ($Role -eq 'admin' -and -not $Mode) { $Mode = 'move' }
    $script:Installing = @{
        team     = 'TEAM MEMBER PC (Editor / Author / Subscriber-Worker) - guide PART D'
        newadmin = 'NEW ADMIN PC (white label or a second business) - opens with an Admin licence (C3 guide)'
        new      = 'ADMIN PC, brand-new (works only with the owner''s Admin key) - guide PART C2'
        move     = 'ADMIN PC (owner), moving from the OLD backup PC - guide PART C1'
    }[$(if ($Role -in @('team', 'newadmin')) { $Role } else { $Mode })]
    Write-Host ''
    Write-Host "Installing: $script:Installing" -ForegroundColor Green
    $move = $null
    if ($Mode -eq 'move') {
        Write-Step 'C1' 'Find your backup folder (from "tubeforge.ps1 move-out" on the old PC)'
        $move = Find-MoveFolder
    }

    # ------------------------------------------------------------ A2/A3: programs
    Write-Step 'A2' 'Free programs: Git, uv, Node.js (asked one by one)'
    Install-Program 'Git' 'git' 'Git.Git' 'it downloads TubeForge and its updates'
    Install-Program 'uv' 'uv' 'astral-sh.uv' 'it runs TubeForge''s Python (and downloads Python itself)'
    Install-Program 'Node.js LTS' 'node' 'OpenJS.NodeJS.LTS' 'it builds the dashboard pages'
    Write-Step 'A3' 'PostgreSQL 16 (the database)'
    Install-Postgres
    Read-PostgresPassword

    # ------------------------------------------------------------ B: TubeForge
    Write-Step 'B1' "Download TubeForge into $AppDir"
    New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
    if (Test-Path -LiteralPath (Join-Path $AppDir '.git')) {
        & (Join-Path $AppDir 'infra\windows\get-tubeforge.ps1') -InstallRoot $InstallRoot -Branch $Branch
    } elseif (Test-Path -LiteralPath $AppDir) {
        Stop-Installer "$AppDir exists but was not downloaded with git. Rename that folder, then run the installer again."
    } else {
        & git clone --branch $Branch "https://github.com/$Repository.git" $AppDir
        if ($LASTEXITCODE -ne 0) { Stop-Installer 'downloading TubeForge failed (git clone). Check the internet connection.' }
    }
    Write-Check 'TubeForge files' 'OK' $AppDir

    Write-Step 'B2' 'Check the PC (doctor)'
    if ((Invoke-Manager 'doctor') -ne 0) { Stop-Installer 'doctor found a red FAIL line (above).' }

    Write-Step 'B3' 'Setup: Python, database, master key, voices, FFmpeg, AI model, pages (10-30 minutes)'
    if ($move) { $env:TUBEFORGE_RESTORE_PENDING = '1' }  # your account comes back with the restore
    if ($Role -eq 'newadmin') { $env:TUBEFORGE_NEW_ADMIN = '1' }  # key and account come with the Admin licence
    $setupArgs = @{}
    if ($Role -eq 'team') { $setupArgs['Edition'] = 'team' }  # no Admin panel on this PC (ADR-0055)
    if ((Invoke-Manager 'setup' $setupArgs) -ne 0) { Stop-Installer 'setup did not finish (the reason is above).' }
    Remove-Item Env:\TUBEFORGE_RESTORE_PENDING, Env:\TUBEFORGE_NEW_ADMIN -ErrorAction SilentlyContinue

    if ($move) {
        Write-Step 'C1' 'Bring your old TubeForge back'
        Write-Host 'Type the key file''s passphrase (the one written on paper), then YES.'
        if ((Invoke-Manager 'restore' @{ File = $move.Dump; KeyFile = $move.Key }) -ne 0) {
            Stop-Installer 'the restore did not finish (the reason is above). Nothing of your backup was lost.'
        }
        if (Test-Path -LiteralPath $move.Media) {
            $target = Join-Path $InstallRoot 'data\media'
            Write-Host "Copying your videos and pictures to $target ..."
            & robocopy $move.Media $target /E /R:1 /W:1 /NFL /NDL /NP /NJH | Out-Host
            if ($LASTEXITCODE -ge 8) { Write-Check 'Media' 'WARN' "not all files were copied; copy $($move.Media) to $target by hand" }
            else { Write-Check 'Media' 'OK' $target }
            $global:LASTEXITCODE = 0  # robocopy: 1 = files copied, which is success
        }
    }

    Write-Step 'B4' 'Database answers this PC only'
    if ((Invoke-Manager 'db-local-only') -ne 0) {
        Write-Check 'Database reach' 'WARN' 'not changed now; later run: tubeforge.ps1 db-local-only'
    }

    Write-Step 'B5' 'Start TubeForge'
    $startArgs = @{}
    if ($NonInteractive) { $startArgs['NoBrowser'] = $true }
    if ((Invoke-Manager 'start' $startArgs) -ne 0) { Stop-Installer 'TubeForge did not start (the reason is above).' }
} finally {
    # Only what this installer set: a password the caller supplied (-NonInteractive) stays theirs.
    if ($script:SetPgPassword) { Remove-Item Env:\TUBEFORGE_PG_SUPERUSER_PASSWORD -ErrorAction SilentlyContinue }
    Remove-Item Env:\PGPASSWORD, Env:\TUBEFORGE_RESTORE_PENDING, Env:\TUBEFORGE_NEW_ADMIN -ErrorAction SilentlyContinue
}

Write-Host ''
Write-Host "Installed: $script:Installing" -ForegroundColor Green
Write-Host 'TubeForge is installed and running: http://127.0.0.1:8765' -ForegroundColor Green
Write-Host 'From now on, start it with the TubeForge icon on the desktop. Restart the PC once today'
Write-Host '(so the database answers this PC only).'
if ($Role -eq 'team') {
    Write-Host 'This is a TEAM MEMBER PC. Open http://127.0.0.1:8765: it shows THIS PC''S CODE.'
    Write-Host '1. Send that code to your Admin (also printed above, or: tubeforge.ps1 pc-code).'
    Write-Host '2. Your Admin makes the licence for your Gmail and role and sends it to you.'
    Write-Host '3. Paste it in the dashboard (or choose the .tflicence file) and choose your password.'
    Write-Host '4. AI Agent Control Center > Providers: add your OWN free AI keys, made with your own Gmail.'
} elseif ($Role -eq 'newadmin') {
    Write-Host 'This is a NEW ADMIN PC. Open http://127.0.0.1:8765: it shows THIS PC''S CODE.'
    Write-Host '1. Send that code to the owner (also: tubeforge.ps1 pc-code), with your name and Gmail.'
    Write-Host '2. The owner makes your Admin licence and sends it to you (text or a .tfadmin file).'
    Write-Host '3. Paste it in the dashboard and choose your password: you are the Admin of this PC.'
    Write-Host '4. Settings > Name and logo, Channels > Add channel, your OWN free AI keys, Settings > Backups.'
} elseif ($Mode -eq 'move') {
    Write-Host 'Sign in with your OLD e-mail and password. If a YouTube channel or Gmail says'
    Write-Host '"Reconnect required", press Reconnect once. Then Settings > Backups > Back up now.'
} else {
    Write-Host 'Sign in with the owner account you just made, then follow PART C2 of the guide:'
    Write-Host 'two-step sign-in, Channels > Add channel, a free Gemini key, Gmail alerts, Settings > Backups.'
}
if ($Role -eq 'team') { Write-Host "The guide: $InstallRoot\Guides\TubeForge - Team member PC guide (C2).txt" }
elseif ($Role -eq 'newadmin') { Write-Host "The guide: $InstallRoot\Guides\TubeForge - New Admin PC guide (C3).txt" }
else { Write-Host "The guide: $InstallRoot\Guides\TubeForge - Admin PC guide (C1).txt" }
exit 0
