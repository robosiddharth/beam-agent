@echo off
REM ======================================================
REM Beam Workstation - Desktop Launcher for Windows CMD
REM ======================================================

set REPO_ROOT=%~dp0
set BEAM_DESKTOP_BEAM_ROOT=%REPO_ROOT:~0,-1%
set BEAM_DESKTOP_PYTHON=%REPO_ROOT%.venv\Scripts\python.exe
set BEAM_DESKTOP_CWD=%REPO_ROOT:~0,-1%
set PYTHONPATH=%REPO_ROOT:~0,-1%;%PYTHONPATH%
set PYTHONUNBUFFERED=1

cd /d "%REPO_ROOT%apps\desktop"

set ELECTRON_EXE=%REPO_ROOT%apps\desktop\node_modules\electron\dist\electron.exe

echo [Beam] Starting Desktop Application with Auto-Backend...
if exist "%ELECTRON_EXE%" (
    start "" /b "%ELECTRON_EXE%" .
) else (
    start "" /b cmd /c npx electron .
)
echo [Beam] Application launched. Backend starts automatically with zero delay.
