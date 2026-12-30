[CmdletBinding()]
param(
    [switch]$RuntimeOnly,
    [string]$TestEnvironment = "",
    [Parameter(ValueFromRemainingArguments=$true)]
    [string[]]$ExtraArgs = @()
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$LockPath = Join-Path $RepoRoot "pm\lock.json"
if (-not (Test-Path -LiteralPath $LockPath)) {
    throw "pm/lock.json not found at $LockPath"
}

$lock = Get-Content -LiteralPath $LockPath -Raw -Encoding UTF8 | ConvertFrom-Json
$uvVersion = "$($lock.packages.uv.version)"
$pyVersionRaw = "$($lock.packages.python.version)"
$pyPin = if ($pyVersionRaw -match '^(\d+\.\d+)') { $matches[1] } else { "3.14" }

$machineArch = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment' -ErrorAction SilentlyContinue).PROCESSOR_ARCHITECTURE
if (-not $machineArch) {
    $machineArch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
}
$arch = if ($machineArch -eq "ARM64") { "arm64" } else { "x64" }
$beamHome = if ($env:BEAM_HOME) { $env:BEAM_HOME } else { Join-Path $env:LOCALAPPDATA "beam" }
$runtimeDir = if ($env:BEAM_RUNTIME_DIR) { $env:BEAM_RUNTIME_DIR } else { Join-Path $beamHome "tools" }
$uvExe = Join-Path $runtimeDir "uv-$uvVersion-win32-$arch\uv.exe"

if (-not (Test-Path -LiteralPath $uvExe)) {
    $artifact = $lock.packages.uv.artifacts."win32-$arch"
    if (-not $artifact -or -not $artifact.url) {
        throw "uv not found at $uvExe and no win32-$arch artifact in pm/lock.json"
    }
    if ($artifact.sha256 -notmatch '^[a-fA-F0-9]{64}$') {
        throw "missing or invalid sha256 for win32-$arch uv in pm/lock.json"
    }
    $tmpZip = Join-Path ([System.IO.Path]::GetTempPath()) ("beam-uv-" + [guid]::NewGuid() + ".zip")
    $extractDir = Join-Path ([System.IO.Path]::GetTempPath()) ("beam-uv-extract-" + [guid]::NewGuid())
    try {
        Invoke-WebRequest -Uri $artifact.url -OutFile $tmpZip -UseBasicParsing
        $actual = (Get-FileHash -LiteralPath $tmpZip -Algorithm SHA256).Hash
        if ($actual -ne $artifact.sha256) {
            throw "uv sha256 mismatch: got $actual (expected $($artifact.sha256))"
        }
        # This is a fresh directory. Avoid loading the PowerShell archive
        # module on cold setup, particularly on busy Windows machines.
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [System.IO.Compression.ZipFile]::ExtractToDirectory($tmpZip, $extractDir)
        $found = Get-ChildItem -LiteralPath $extractDir -Filter "uv.exe" -File -Recurse | Select-Object -First 1
        if (-not $found) { throw "uv.exe not found inside downloaded archive" }
        $destination = Split-Path -Parent $uvExe
        New-Item -ItemType Directory -Path $destination -Force | Out-Null
        Get-ChildItem -LiteralPath $found.DirectoryName -File | Copy-Item -Destination $destination -Force
    } finally {
        Remove-Item -LiteralPath $extractDir -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $tmpZip -Force -ErrorAction SilentlyContinue
    }
}

$prevOutEnc = [Console]::OutputEncoding
$bootPy = $null
try {
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    $prevUvSys = $env:UV_SYSTEM_PYTHON
    $prevUvNoProj = $env:UV_NO_PROJECT
    $env:UV_SYSTEM_PYTHON = "1"
    $env:UV_NO_PROJECT = "1"
    try {
        & $uvExe python install $pyPin *> $null
        $foundOut = & $uvExe python find --managed-python $pyPin 2>$null
        if ($LASTEXITCODE -eq 0 -and $foundOut) {
            $bootPy = "$($foundOut | Select-Object -First 1)".Trim()
        }
    } finally {
        if ($null -eq $prevUvSys) { Remove-Item Env:UV_SYSTEM_PYTHON -ErrorAction SilentlyContinue } else { $env:UV_SYSTEM_PYTHON = $prevUvSys }
        if ($null -eq $prevUvNoProj) { Remove-Item Env:UV_NO_PROJECT -ErrorAction SilentlyContinue } else { $env:UV_NO_PROJECT = $prevUvNoProj }
    }
} finally {
    [Console]::OutputEncoding = $prevOutEnc
}

if (-not $bootPy -or -not (Test-Path -LiteralPath $bootPy)) {
    throw "bootstrap Python lookup failed"
}

$pmArgs = @("-m", "pm.cli", "install", "--trust-recorded", "--test-environment=$TestEnvironment")
if ($ExtraArgs) {
    $pmArgs += $ExtraArgs
}

Push-Location $RepoRoot
try {
    & $bootPy @pmArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if (-not $RuntimeOnly) {
        $completion = Join-Path $RepoRoot "beam_cli\source_completion.py"
        if (Test-Path -LiteralPath $completion) {
            & $bootPy -I -B -X utf8 $completion --source $RepoRoot
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
    }
} finally {
    Pop-Location
}
exit 0
