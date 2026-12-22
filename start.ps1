#requires -Version 5.1
<#
.SYNOPSIS
    One-command launcher for PlaylistDrop on Windows.

.DESCRIPTION
    Creates the Python virtual environment and installs dependencies if needed,
    builds the React frontend if it is missing (or when -Rebuild is passed),
    applies database migrations, and starts the Django server.

.EXAMPLE
    .\start.ps1
    .\start.ps1 -Port 8080
    .\start.ps1 -Rebuild
#>
param(
    [int]$Port = 8000,
    [switch]$Rebuild
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path $Python)) {
    Write-Host "Creating Python virtual environment..." -ForegroundColor Cyan
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m venv .venv
    } else {
        & python -m venv .venv
    }
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment. Install Python 3.12+ first." }
    & $Python -m pip install --upgrade pip
    & $Python -m pip install -r (Join-Path $Root "backend\requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Could not install Python dependencies." }
}

$DistIndex = Join-Path $Root "frontend\dist\index.html"
if ($Rebuild -or -not (Test-Path $DistIndex)) {
    Write-Host "Building the React frontend..." -ForegroundColor Cyan
    Push-Location (Join-Path $Root "frontend")
    try {
        & npm install
        if ($LASTEXITCODE -ne 0) { throw "npm install failed." }
        & npm run build
        if ($LASTEXITCODE -ne 0) { throw "npm run build failed." }
    } finally {
        Pop-Location
    }
}

if (-not $env:DJANGO_DEBUG) { $env:DJANGO_DEBUG = "false" }

# If an instance is already serving this port, point at it instead of failing
# with a confusing "address already in use" error.
try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health/" -TimeoutSec 2 -ErrorAction Stop
    if ($health.app -eq "PlaylistDrop") {
        Write-Host ""
        Write-Host "  PlaylistDrop is already running at http://127.0.0.1:$Port" -ForegroundColor Green
        Write-Host "  Stop that instance first if you want to restart it with new settings." -ForegroundColor DarkGray
        Write-Host ""
        exit 0
    }
} catch {
    # Nothing healthy on that port - carry on and start a fresh instance.
}

Push-Location (Join-Path $Root "backend")
try {
    & $Python manage.py migrate --noinput | Out-Null
    Write-Host ""
    Write-Host "  PlaylistDrop is starting at http://127.0.0.1:$Port" -ForegroundColor Green
    Write-Host "  Press Ctrl+C to stop." -ForegroundColor DarkGray
    Write-Host ""
    & $Python manage.py runserver "127.0.0.1:$Port" --noreload
} finally {
    Pop-Location
}
