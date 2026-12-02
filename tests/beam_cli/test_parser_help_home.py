"""The top-level parser's help text must not trip the wrong-profile fallback warning.

``main._apply_profile_override`` builds the parser (``top_level_value_flag_sets``) before it
re-homes the process to the sticky ``active_profile``; a help string that resolved the home through
``get_beam_home()`` printed ``[BEAM_HOME fallback] ... wrong profile`` on every ``beam``
command for users of ``beam profile use`` (#112319, also reported in #112839).
"""

from pathlib import Path

import pytest


@pytest.fixture
def sticky_profile_home(monkeypatch, tmp_path):
    import beam_constants

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("BEAM_HOME", raising=False)
    monkeypatch.delenv("BEAM_HOME", raising=False)
    root = tmp_path / ".beam"
    (root / "profiles" / "coder").mkdir(parents=True)
    (root / "active_profile").write_text("coder\n", encoding="utf-8")
    monkeypatch.setattr(beam_constants, "_profile_fallback_warned", False)
    return root


def test_building_the_parser_before_the_profile_override_stays_silent(sticky_profile_home, capsys):
    from beam_cli._parser import build_top_level_parser

    build_top_level_parser()

    assert "BEAM_HOME fallback" not in capsys.readouterr().err
    assert "BEAM_HOME fallback" not in capsys.readouterr().err


def test_help_text_names_the_profile_config_once_the_process_is_re_homed(sticky_profile_home, monkeypatch):
    from beam_cli._parser import _cfg_path

    monkeypatch.setenv("BEAM_HOME", str(sticky_profile_home / "profiles" / "coder"))

    assert _cfg_path() == "~/.beam/profiles/coder/config.yaml"
