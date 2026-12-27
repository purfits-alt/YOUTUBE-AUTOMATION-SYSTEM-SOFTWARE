<#
.SYNOPSIS
  New Admin PC installer (C3) - a separate Admin: a white-label customer or the owner's second
  business with new channels (owner decision D-18). TubeForge installs empty and stays locked until
  the Admin licence the owner makes for this PC is pasted in. Guide: docs/NEW_ADMIN_PC_GUIDE.md.

.DESCRIPTION
  A small front door for install-tubeforge.ps1 (owner request 2026-12-27: separate installers and
  downloads for each kind of PC; D-18: new Admin PCs). It never asks "Which PC is this?": this
  file installs only one kind of PC. Only the owner's PC makes Admin licences (ADR-0055, D-18).

.EXAMPLE
  cd $env:USERPROFILE\Downloads
  curl.exe -L -o install-new-admin-pc.ps1 https://raw.githubusercontent.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/main/infra/windows/install-new-admin-pc.ps1
  powershell -ExecutionPolicy Bypass -File .\install-new-admin-pc.ps1
#>
[CmdletBinding()]
param(
    [string]$InstallRoot = 'D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE',
    [string]$Branch = 'main',
    [string]$Repository = 'purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE',

    [switch]$Yes,
    [switch]$NonInteractive
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# The main installer: next to this file inside TubeForge; otherwise always the newest one,
# downloaded beside this file (an older copy in Downloads is replaced).
$main = Join-Path $PSScriptRoot 'install-tubeforge.ps1'
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'tubeforge.ps1'))) {
    $url = "https://raw.githubusercontent.com/$Repository/$Branch/infra/windows/install-tubeforge.ps1"
    Write-Host "Downloading the installer: $url"
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $main
}
$named = @{ InstallRoot = $InstallRoot; Branch = $Branch; Repository = $Repository; Role = 'newadmin'; Mode = 'new' }

if ($Yes) { $named['Yes'] = $true }
if ($NonInteractive) { $named['NonInteractive'] = $true }
& $main @named
exit $LASTEXITCODE
