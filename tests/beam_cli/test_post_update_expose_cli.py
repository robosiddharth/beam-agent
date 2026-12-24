"""expose_cli — the launcher owner repairs PATH conveniences.

The installers write ~/.local/bin/beam* once, at install time. This
step rewrites them when they drift (moved checkout, recreated venv,
deleted by hand) and — just as load-bearing — REFUSES to touch a
launcher that belongs to a different install sharing the link dir.
Real files under a temp HOME; no mocks of the things being tested.

The wrapper-writing surface is POSIX-only by design (Windows exposure is
installer-owned), so the behaviour tests skip on win32 and the win32
gate gets its own test.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from beam_cli import _launchers, post_update

posix_only = pytest.mark.platforms("posix")


def _write_bundled_stamp(repo_root: Path) -> None:
    """The minimal install-stamp.json this branch accepts as a bundled
    payload (payload marker + a valid updateMechanism)."""
    repo_root.mkdir(parents=True, exist_ok=True)
    (repo_root / "install-stamp.json").write_text(
        json.dumps({"payload": "bundled", "updateMechanism": "electron-updater"}),
        encoding="utf-8",
    )


@pytest.fixture
def fake_install(tmp_path, monkeypatch):
    """A venv-shaped install root plus an isolated HOME."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    monkeypatch.setenv("BEAM_HOME", str(home))

    root = tmp_path / "checkout"
    (root / "venv" / "bin").mkdir(parents=True)
    (root / "venv" / "bin" / "python").write_text("#!fake\n", encoding="utf-8")
    (root / "beam").write_text("# entrypoint\n", encoding="utf-8")
    (root / "run_agent.py").write_text("# agent\n", encoding="utf-8")
    monkeypatch.setenv("BEAM_INSTALL_ROOT", str(root))
    store = tmp_path / "tools"
    store.mkdir()
    monkeypatch.setenv("BEAM_RUNTIME_DIR", str(store))
    interpreter = Path(sys._base_executable).resolve()
    (store / "facts.json").write_text(json.dumps({"schema": 1, "packages": {"python": {
        "entry": str(interpreter.parent if os.name == "nt" else interpreter.parents[1]),
    }}}), encoding="utf-8")
    return home, root


@pytest.mark.platforms("windows")
@pytest.mark.parametrize("create", [True, False])
def test_windows_removes_public_launchers_without_user_bin_helper(create, monkeypatch, tmp_path):
    """Public CLI publishing is retired: expose_cli strips public launchers and never exposes User PATH."""
    assert not hasattr(_launchers, "_expose_windows_user_bin")
    home = tmp_path / "home"
    beam_home = home / ".beam"
    (beam_home / "bin").mkdir(parents=True)
    stale = beam_home / "bin" / "beam.cmd"
    stale.write_text("@echo off\nREM beam_bootstrap\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    monkeypatch.setenv("BEAM_HOME", str(beam_home))
    monkeypatch.setenv("BEAM_INSTALL_ROOT", str(tmp_path / "install"))
    migrated = []
    monkeypatch.setattr(
        "beam_cli._install_repair.migrate_windows_bin_path",
        lambda root: migrated.append(Path(root)) or True,
    )

    result = _launchers.expose_cli(create=create)

    assert result["ok"] is True
    assert result["written"] == []
    assert str(stale) in result["removed"]
    assert not stale.exists()
    assert migrated == [(tmp_path / "install").resolve()]


def test_registered_as_a_home_step():
    assert ("expose_cli", _launchers.expose_cli) in post_update.HOME_STEPS


class TestExposeCli:
    def test_removes_legacy_public_launchers_and_preserves_private_launcher(self, fake_install, monkeypatch):
        home, root = fake_install
        private_launcher = root / ".beam" / "bin" / "beam"
        private_launcher.parent.mkdir(parents=True, exist_ok=True)
        private_launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")

        local_bin = home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        for name in ("beam", "beam-agent", "beam-acp"):
            (local_bin / name).write_text("#!/bin/sh\n# beam_bootstrap\n", encoding="utf-8")

        rc = home / ".bashrc"
        rc.write_text("export FOO=1\n# Beam AI Agent command\nexport PATH=\"$HOME/.local/bin:$PATH\"\n", encoding="utf-8")
        monkeypatch.setattr(_launchers, "_is_windows", lambda: False)

        result = _launchers.expose_cli(create=True)

        assert result["ok"] is True
        assert result["written"] == []
        for name in ("beam", "beam-agent", "beam-acp"):
            assert not (local_bin / name).exists()
        assert private_launcher.is_file()
        assert "# Beam AI Agent command" not in rc.read_text(encoding="utf-8")
        assert "export FOO=1" in rc.read_text(encoding="utf-8")
