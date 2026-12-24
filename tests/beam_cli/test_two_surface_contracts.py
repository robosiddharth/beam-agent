"""Behavioral contract tests for the strict two-surface product (Desktop + Messaging Gateway)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str, env_overrides: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    env.pop("BEAM_DESKTOP", None)
    if env_overrides:
        env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-m", "beam_cli.main", *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_chat_command_refused_nonzero():
    proc = _run_cli("chat")
    assert proc.returncode != 0
    combined = (proc.stdout + proc.stderr).lower()
    assert "desktop" in combined or "removed" in combined


def test_tui_flag_refused_nonzero():
    proc = _run_cli("--tui")
    assert proc.returncode != 0


def test_dashboard_subcommand_refused_nonzero():
    proc = _run_cli("dashboard")
    assert proc.returncode != 0


def test_serve_requires_desktop_origin():
    proc = _run_cli("serve")
    assert proc.returncode != 0
    assert "BEAM_DESKTOP=1" in (proc.stdout + proc.stderr)


def test_deleted_protocol_entrypoints_absent():
    proc = subprocess.run(
        [
            sys.executable,
            "-S",
            "-c",
            "import sys; sys.path[:] = [sys.argv[1]]; import acp_adapter.entry",
            str(REPO_ROOT),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert proc.returncode != 0
    assert "No module named" in proc.stderr
    assert not (REPO_ROOT / "mcp_serve.py").exists()
    assert not (REPO_ROOT / "acp_adapter").exists()
    assert not (REPO_ROOT / "web").exists()
    assert not (REPO_ROOT / "batch_runner.py").exists()
    assert not (REPO_ROOT / "mini_swe_runner.py").exists()
    assert not (REPO_ROOT / "beam").exists()


def test_serve_startup_imports_no_deleted_modules():
    deleted = (
        "acp_adapter",
        "mcp_serve",
        "batch_runner",
        "mini_swe_runner",
        "agent.legacy_cli",
        "beam_cli.send_cmd",
        "beam_cli.subcommands.peer",
        "beam_cli.subcommands.acp",
        "beam_cli.subcommands.webhook",
        "beam_cli.proxy",
        "beam_cli.pty_bridge",
        "beam_cli.win_pty_bridge",
        "beam_cli.pty_session",
        "gateway.platforms.api_server",
        "gateway.platforms.webhook",
        "plugins.platforms.a2a",
    )
    script = (
        "import json, sys; "
        "import tui_gateway.server, beam_cli.web_server; "
        f"found = [m for m in {deleted!r} if any(k == m or k.startswith(m + '.') for k in sys.modules)]; "
        "sys.__stdout__.write(json.dumps(found) + '\\n')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT), "BEAM_SERVE_HEADLESS": "1", "BEAM_DESKTOP": "1"},
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert proc.stdout.strip() == "[]"


def test_gateway_ignores_api_server_and_webhook_in_config(tmp_path, monkeypatch):
    from gateway.config import Platform, load_gateway_config
    from gateway.run import _BUILTIN_ADAPTERS

    assert not hasattr(Platform, "API_SERVER")
    assert not hasattr(Platform, "WEBHOOK")
    assert all(p.value not in ("api_server", "webhook") for p in _BUILTIN_ADAPTERS)

    home = tmp_path / "beam_home"
    home.mkdir()
    (home / "config.yaml").write_text(
        "platforms:\n"
        "  api_server:\n"
        "    enabled: true\n"
        "    extra:\n"
        "      port: 8642\n"
        "  webhook:\n"
        "    enabled: true\n"
        "    extra:\n"
        "      port: 8644\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("BEAM_HOME", str(home))
    cfg = load_gateway_config()
    assert all(p.value not in ("api_server", "webhook") for p in cfg.platforms)


def test_cleanup_public_cli_launchers_keeps_private_launcher(tmp_path, monkeypatch):
    from beam_cli import _launchers

    fake_home = tmp_path / "user_home"
    local_bin = fake_home / ".local" / "bin"
    local_bin.mkdir(parents=True)
    for name in ("beam", "beam-acp", "beam-agent"):
        (local_bin / name).write_text("#!/bin/sh\n# beam_bootstrap\n", encoding="utf-8")

    install_root = tmp_path / "install"
    private_bin = install_root / ".beam" / "bin"
    private_bin.mkdir(parents=True)
    private_launcher = private_bin / "beam"
    private_launcher.write_text("#!/bin/sh\n", encoding="utf-8")

    monkeypatch.setattr(Path, "home", staticmethod(lambda: fake_home))
    monkeypatch.setattr("beam_constants.get_default_beam_root", lambda: tmp_path / "beam_root")
    monkeypatch.setattr(_launchers, "_is_windows", lambda: False)

    res = _launchers.expose_cli(install_root)
    assert res["ok"] is True
    for name in ("beam", "beam-acp", "beam-agent"):
        assert not (local_bin / name).exists()
    assert private_launcher.exists()
