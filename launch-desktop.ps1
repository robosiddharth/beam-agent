# ======================================================
# Beam Workstation - Desktop Launcher for PowerShell
# ======================================================

param (
    [switch]$Dev,
    [switch]$Rebuild,
    [switch]$Foreground
)

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

# Set environment variables for instant, zero-delay backend resolution
$env:BEAM_DESKTOP_BEAM_ROOT = $RepoRoot
$env:BEAM_DESKTOP_PYTHON = "$RepoRoot\.venv\Scripts\python.exe"
$env:BEAM_DESKTOP_CWD = $RepoRoot
$env:PYTHONPATH = if ($env:PYTHONPATH) { "$RepoRoot;$($env:PYTHONPATH)" } else { $RepoRoot }
$env:PYTHONUNBUFFERED = "1"
if (-not $env:BEAM_HOME) { $env:BEAM_HOME = "$HOME\.beam" }

Set-Location -Path "$RepoRoot\apps\desktop"

if ($Rebuild) {
    Write-Host "[Beam] Rebuilding production assets..." -ForegroundColor Yellow
    npm run build
}

$ElectronExe = "$RepoRoot\apps\desktop\node_modules\electron\dist\electron.exe"

if ($Dev) {
    Write-Host "[Beam] Starting in Development Mode (Hot Reload)..." -ForegroundColor Cyan
    npm run dev
} elseif ($Foreground) {
    Write-Host "[Beam] Starting Desktop Application (Foreground with logs)..." -ForegroundColor Green
    if (Test-Path $ElectronExe) {
        & $ElectronExe .
    } else {
        npx electron .
    }
} else {
    Write-Host "[Beam] Starting Desktop Application..." -ForegroundColor Green
    if (Test-Path $ElectronExe) {
        Start-Process -FilePath $ElectronExe -ArgumentList "." -WorkingDirectory "$RepoRoot\apps\desktop" -WindowStyle Hidden
    } else {
        Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npx", "electron", "." -WorkingDirectory "$RepoRoot\apps\desktop" -WindowStyle Hidden
    }
    Write-Host "[Beam] Application launched successfully in background. Backend starts automatically with zero delay." -ForegroundColor Cyan
}
