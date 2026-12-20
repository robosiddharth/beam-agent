"""Security-boundary regressions for tui_gateway/methods_tools.py."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from tui_gateway import server


@pytest.mark.parametrize(
    "bad_name",
    ["../evil", "a/b", "a\\b", ".", "..", "/abs/plugin", "C:\\abs\\plugin"],
)
def test_plugins_update_rejects_traversal_and_absolute_names(tmp_path, monkeypatch, bad_name):
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()
    called = []

    fake_pc = SimpleNamespace(_plugins_dir=lambda: plugins_dir)
    fake_cat = SimpleNamespace(
        catalog_install_record=lambda target: called.append(("record", target)) or {"name": "x"},
        repin_catalog_plugin=lambda *a, **kw: called.append(("repin", a, kw)),
    )

    real_tools_mod = server._tools_mod

    def fake_tools_mod(name: str):
        if name == "beam_cli.plugins_cmd":
            return fake_pc
        if name == "beam_cli.plugins_cmd_catalog":
            return fake_cat
        return real_tools_mod(name)

    monkeypatch.setattr(server, "_tools_mod", fake_tools_mod)

    resp = server._plugins_update(1, {"name": bad_name})
    assert resp["error"]["code"] == 4019
    assert called == []


@pytest.mark.parametrize(
    "bad_env_var",
    ["LD_PRELOAD", "PATH", "PYTHONPATH", "NODE_OPTIONS", "BEAM_HOME", "BAD-NAME", "1FOO", "FOO;bar"],
)
def test_mcp_set_api_key_rejects_denied_or_malformed_env_var(tmp_path, monkeypatch, bad_env_var):
    home = tmp_path / "beam_home"
    home.mkdir()
    (home / "config.yaml").write_text(
        "mcp_servers:\n  svc:\n    url: https://mcp.example.com\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("BEAM_HOME", str(home))

    saved = []
    import beam_cli.config as cfg_mod

    monkeypatch.setattr(cfg_mod, "save_env_value", lambda k, v: saved.append((k, v)))

    resp = server._methods["mcp.servers.set_api_key"](
        1,
        {"name": "svc", "value": "secret-token", "env_var": bad_env_var},
    )
    assert resp["error"]["code"] == 4063
    assert saved == []


def test_dispatch_quick_blocks_dangerous_command(monkeypatch):
    monkeypatch.setattr(
        server,
        "_load_cfg",
        lambda: {"quick_commands": {"nuke": {"type": "exec", "command": "rm -rf /"}}},
    )
    called = []
    monkeypatch.setattr(server.subprocess, "run", lambda *a, **kw: called.append((a, kw)))

    resp = server._dispatch_quick(1, {}, None, "nuke", "")
    assert resp["error"]["code"] == 4005
    assert called == []


def test_dispatch_quick_handles_timeout_cleanly(monkeypatch):
    monkeypatch.setattr(
        server,
        "_load_cfg",
        lambda: {"quick_commands": {"slow": {"type": "exec", "command": "echo hi"}}},
    )

    def raise_timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="echo hi", timeout=30)

    monkeypatch.setattr(server.subprocess, "run", raise_timeout)

    resp = server._dispatch_quick(1, {}, None, "slow", "")
    assert resp["error"]["code"] == 5002
    assert "timed out" in resp["error"]["message"].lower()
