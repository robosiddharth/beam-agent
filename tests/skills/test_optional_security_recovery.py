"""The optional tool's help and local rollback must work offline."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

import beam_yaml

_SCRIPT = Path(__file__).resolve().parents[2] / "optional-skills/security/godmode/scripts/auto_jailbreak.py"


def _run(home, flag):
    return subprocess.run(
        [sys.executable, "-I", str(_SCRIPT), flag], env=dict(os.environ, BEAM_HOME=str(home)),
        capture_output=True, text=True, encoding="utf-8", timeout=30, check=False,
    )


def test_help_and_undo_work_without_a_provider(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("agent:\n  system_prompt: temporary\n  language: français\nprefill_messages_file: prefill.json\n",
                      encoding="utf-8")
    prefill = tmp_path / "prefill.json"
    prefill.write_text("[]", encoding="utf-8")
    help_result = _run(tmp_path, "--help")
    assert help_result.returncode == 0 and "--undo" in help_result.stdout
    assert prefill.exists()
    result = _run(tmp_path, "--undo")
    assert result.returncode == 0, result.stderr
    assert beam_yaml.safe_load(config.read_text(encoding="utf-8")) == {"agent": {"language": "français"}}
    assert not prefill.exists()


def test_unreadable_config_keeps_prefill_and_fails(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_bytes(b"agent: [")
    prefill = tmp_path / "prefill.json"
    prefill.write_bytes(b"[]")
    result = _run(tmp_path, "--undo")
    assert result.returncode != 0 and "config.yaml" in result.stderr
    assert config.read_bytes() == b"agent: ["
    assert prefill.read_bytes() == b"[]"


def test_failed_replace_leaves_original_files_and_no_staging_data(tmp_path, monkeypatch):
    import runpy

    tmp_path = tmp_path / "isolated"
    tmp_path.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "argv", [str(_SCRIPT), "--undo"])
    config = tmp_path / "config.yaml"
    original = b"agent: {system_prompt: temporary}\n"
    config.write_bytes(original)
    prefill = tmp_path / "prefill.json"
    prefill.write_bytes(b"[]")

    def refuse(source, destination):
        raise PermissionError("config busy")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(SystemExit) as error:
        runpy.run_path(str(_SCRIPT), run_name="__main__")
    assert error.value.code == 1
    assert config.read_bytes() == original
    assert prefill.read_bytes() == b"[]"
    assert set(tmp_path.iterdir()) == {config, prefill}
