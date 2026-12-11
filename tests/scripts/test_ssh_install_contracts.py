"""Contract tests for P3 SSH install/repair (--gateway-service, marker, Windows PS script)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
INSTALL_SH = REPO_ROOT / "scripts" / "install.sh"
INSTALL_PS1 = REPO_ROOT / "scripts" / "install.ps1"
REMOTE_INSTALL_TS = REPO_ROOT / "apps" / "desktop" / "electron" / "remote-install.ts"
SSH_GUIDE_MD = REPO_ROOT / "website" / "docs" / "user-guide" / "desktop" / "ssh-remote-setup.md"


def test_install_sh_gateway_service_flag_and_syntax():
    text = INSTALL_SH.read_text(encoding="utf-8-sig")
    assert "--gateway-service" in text
    assert "gateway install --if-missing --start-now" in text
    assert '"launcher"' in text
    assert '"installRoot"' in text
    assert '"version"' in text

    bash = shutil.which("bash")
    if bash:
        proc = subprocess.run([bash, "-n", str(INSTALL_SH)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr


def test_install_ps1_marker_includes_private_launcher_and_syntax():
    text = INSTALL_PS1.read_text(encoding="utf-8-sig")
    assert "launcher = $launcher" in text
    assert "installRoot = $InstallDir" in text

    pwsh = shutil.which("powershell") or shutil.which("pwsh")
    if pwsh:
        cmd = (
            "$err = $null; "
            f"[void][System.Management.Automation.Language.Parser]::ParseFile('{INSTALL_PS1}', [ref]$null, [ref]$err); "
            "if ($err.Count -gt 0) { $err | ForEach-Object { Write-Error $_ }; exit 1 }"
        )
        proc = subprocess.run([pwsh, "-NoProfile", "-Command", cmd], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr


def test_remote_install_ts_and_windows_guide_present():
    ts = REMOTE_INSTALL_TS.read_text(encoding="utf-8-sig")
    assert "https://raw.githubusercontent.com/robosiddharth/beam-agent" in ts
    assert "--non-interactive --gateway-service --commit" in ts
    assert ".beam\\\\bin\\\\beam.exe" in ts
    assert "gateway install --if-missing --start-now" in ts
    assert "Add-ToPath" not in ts and "Set-LauncherUserPath" not in ts
    assert SSH_GUIDE_MD.is_file()
