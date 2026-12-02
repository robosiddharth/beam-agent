@echo off
REM ============================================================================
REM Beam AI Agent Installer for Windows (CMD wrapper)
REM ============================================================================
REM This batch file launches the PowerShell installer for users running CMD.
REM
REM Usage (local-first, offline): run the bundled install.ps1 directly.
REM   powershell -ExecutionPolicy ByPass -File "%~dp0install.ps1"
REM ============================================================================

echo.
echo  Beam AI Agent Installer
echo  Launching PowerShell installer...
echo.

powershell -ExecutionPolicy ByPass -NoProfile -File "%~dp0install.ps1"

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo  Installation failed. Please try running PowerShell directly:
    echo    powershell -ExecutionPolicy ByPass -File "%~dp0install.ps1"
    echo.
    pause
    exit /b 1
)
