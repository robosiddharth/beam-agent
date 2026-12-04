[CmdletBinding()]
param(
    [switch]$RuntimeOnly,
    [string]$TestEnvironment = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Installer = Join-Path $RepoRoot "scripts\install.ps1"

$ArgsList = @("-Dir", $RepoRoot, "-NonInteractive")
if ($RuntimeOnly) {
    $ArgsList += "-RuntimeOnly"
}
if ($TestEnvironment) {
    $ArgsList += @("-TestEnvironment", $TestEnvironment)
}

& powershell -NoProfile -ExecutionPolicy Bypass -File $Installer @ArgsList
exit $LASTEXITCODE
