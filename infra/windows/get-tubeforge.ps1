<#
.SYNOPSIS
  Download (or update) TubeForge into D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app.

.DESCRIPTION
  Uses git if it is installed (recommended: makes updates easy), otherwise downloads the
  branch as a ZIP from GitHub. Nothing else is installed or changed.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File get-tubeforge.ps1 -Branch phase-1-foundation
#>
[CmdletBinding()]
param(
    [string]$InstallRoot = 'D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE',
    [string]$Branch = 'main',
    [string]$Repository = 'purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$appDir = Join-Path $InstallRoot 'app'
New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null

$git = Get-Command git -ErrorAction SilentlyContinue
if ($git) {
    if (Test-Path -LiteralPath (Join-Path $appDir '.git')) {
        # A running TubeForge keeps using the old version; stop it first (setup starts it again).
        $manager = Join-Path $appDir 'infra\windows\tubeforge.ps1'
        if (Test-Path -LiteralPath $manager) {
            & powershell -NoProfile -ExecutionPolicy Bypass -File $manager stop -InstallRoot $InstallRoot
        }
        $before = [string](& git -C $appDir rev-parse HEAD)
        & git -C $appDir fetch origin $Branch
        if ($LASTEXITCODE -ne 0) { throw 'Could not download the update (git fetch failed). Check the internet connection.' }
        # Files changed inside the app folder would stop git from updating: put them aside safely.
        $changed = @(& git -C $appDir status --porcelain --untracked-files=no)
        if ($changed.Count -gt 0) {
            $label = "tubeforge-update $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
            & git -C $appDir stash push -m $label
            if ($LASTEXITCODE -ne 0) { throw 'Changed files in the app folder could not be put aside (git stash failed).' }
            Write-Host "$($changed.Count) changed file(s) in the app folder were put aside safely (git stash '$label')." -ForegroundColor Yellow
        }
        & git -C $appDir checkout $Branch
        if ($LASTEXITCODE -ne 0) { throw "git could not switch to $Branch." }
        & git -C $appDir merge --ff-only "origin/$Branch"
        if ($LASTEXITCODE -ne 0) { throw 'The app folder has its own changes, so it cannot be updated. Rename it and run this script again.' }
        $after = [string](& git -C $appDir rev-parse HEAD)
        $version = [string](& git -C $appDir log -1 '--format=%h from %cd' '--date=format:%Y-%m-%d %H:%M')
        if ($before.Trim() -eq $after.Trim()) {
            Write-Host "Already the newest version ($version)." -ForegroundColor Green
        } else {
            Write-Host "Updated to the newest version ($version)." -ForegroundColor Green
        }
    } else {
        & git clone --branch $Branch "https://github.com/$Repository.git" $appDir
        if ($LASTEXITCODE -ne 0) { throw 'git clone failed' }
    }
} else {
    if (Test-Path -LiteralPath $appDir) { throw "$appDir exists. Install git for updates, or rename that folder first." }
    $zip = Join-Path $env:TEMP "tubeforge-$Branch.zip"
    $extract = Join-Path $env:TEMP "tubeforge-$Branch"
    Invoke-WebRequest -Uri "https://github.com/$Repository/archive/refs/heads/$Branch.zip" -OutFile $zip -UseBasicParsing
    if (Test-Path -LiteralPath $extract) { Remove-Item -LiteralPath $extract -Recurse -Force }
    Expand-Archive -LiteralPath $zip -DestinationPath $extract
    $inner = Get-ChildItem -LiteralPath $extract -Directory | Select-Object -First 1
    Move-Item -LiteralPath $inner.FullName -Destination $appDir
    Remove-Item -LiteralPath $zip, $extract -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "TubeForge files are in: $appDir" -ForegroundColor Green
Write-Host "Planning documents:     $(Join-Path $appDir 'docs')"
Write-Host "Next step:              & `"$(Join-Path $appDir 'infra\windows\tubeforge.ps1')`" setup   (then: start)"
Write-Host "Next time, one command updates everything: tubeforge.ps1 update" -ForegroundColor Cyan
