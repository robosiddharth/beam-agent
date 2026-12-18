"""Chat startup must explain a mixed-version ImportError (#96900).

A half-updated install can ship a newer ``cli.py`` that imports
``resolve_turn_limit`` / ``split_model_config_default`` from
``beam_cli.config`` while the older ``config.py`` does not export them.
Construction of ``BeamCLI`` then dies before the agent-setup mixin can
print ``partial_update_hint``. ``cmd_chat`` is the load-bearing catch:
bare ``beam`` and ``beam chat`` (including the fast-chat launch path)
all go through it.
"""

from argparse import Namespace
import io
import sys
import types

import pytest

from beam_constants import emit_partial_update_hint


def _chat_args(**overrides):
    base = {
        "continue_last": None,
        "model": None,
        "provider": None,
        "resume": None,
        "no_restore_cwd": False,
        "toolsets": None,
        "skills": None,
        "tui": False,
        "tui_dev": False,
        "cli": True,
        "verbose": None,
        "quiet": True,
        "query": "hello",
        "image": None,
        "worktree": False,
        "checkpoints": False,
        "pass_session_id": False,
        "max_turns": None,
        "ignore_rules": False,
        "ignore_user_config": False,
        "safe_mode": False,
        "compact": False,
        "source": None,
        "yolo": False,
        "accept_hooks": False,
    }
    base.update(overrides)
    return Namespace(**base)


def _missing_config_name_error(name: str = "resolve_turn_limit") -> ImportError:
    exc = ImportError(
        f"cannot import name '{name}' from 'beam_cli.config'"
    )
    exc.name = "beam_cli.config"
    return exc


@pytest.fixture
def main_mod(monkeypatch):
    import beam_cli.main as mod

    monkeypatch.setattr(mod, "_has_any_provider_configured", lambda: True)
    monkeypatch.setattr(mod, "_sync_bundled_skills_for_startup", lambda: None)
    monkeypatch.setattr(mod, "_termux_should_prefetch_update_check", lambda: False)
    monkeypatch.setattr(mod, "_pin_kanban_board_env", lambda: None)
    monkeypatch.setattr(mod, "_resolve_session_by_name_or_id", lambda val: val)
    return mod


def test_emit_hint_for_missing_resolve_turn_limit():
    exc = _missing_config_name_error("resolve_turn_limit")
    buf = io.StringIO()

    assert emit_partial_update_hint(exc, file=buf) is True
    text = buf.getvalue()
    assert "resolve_turn_limit" in text
    assert "beam update" in text




def test_emit_hint_stays_silent_for_third_party_import_error():
    exc = ImportError("cannot import name 'dumps' from 'requests'")
    exc.name = "requests"
    buf = io.StringIO()
    assert emit_partial_update_hint(exc, file=buf) is False
    assert buf.getvalue() == ""
