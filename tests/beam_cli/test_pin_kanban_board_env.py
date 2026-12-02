"""Tests for `pin_kanban_board_env`, called from `cmd_chat` via `_prepare_agent_startup`.

Regression coverage for #20074: a chat session must export the active kanban
board into `BEAM_KANBAN_BOARD` at boot so subprocess shell-outs (e.g.
`beam kanban …`) inherit the same board the in-process kanban tools resolve.
Without this, a concurrent `beam kanban boards switch` from another session
can flip the global current-board file mid-turn and silently divert the
shell calls to a different DB.
"""
import os

import pytest

from beam_cli import startup_env


@pytest.fixture(autouse=True)
def _isolate_kanban_board_env():
    """Snapshot `BEAM_KANBAN_BOARD` and restore it after the test.

    `pin_kanban_board_env()` writes to ``os.environ`` directly, bypassing any
    ``monkeypatch.setenv`` tracking. Without this fixture the mutation leaks
    into subsequent tests and breaks anything that resolves a kanban path from
    the env (e.g. ``TestSharedBoardPaths`` in test_kanban_db.py).
    """
    prev = os.environ.get("BEAM_KANBAN_BOARD")
    os.environ.pop("BEAM_KANBAN_BOARD", None)
    try:
        yield
    finally:
        if prev is None:
            os.environ.pop("BEAM_KANBAN_BOARD", None)
        else:
            os.environ["BEAM_KANBAN_BOARD"] = prev


def test_pin_writes_resolved_board_when_env_unset(monkeypatch):
    import beam_cli.kanban_db as kdb
    monkeypatch.setattr(kdb, "get_current_board", lambda: "space")

    startup_env.pin_kanban_board_env()

    assert os.environ.get("BEAM_KANBAN_BOARD") == "space"


def test_pin_does_not_overwrite_existing_env(monkeypatch):
    monkeypatch.setenv("BEAM_KANBAN_BOARD", "preset")

    import beam_cli.kanban_db as kdb

    def _explode():
        raise AssertionError("get_current_board must not be called when env is set")

    monkeypatch.setattr(kdb, "get_current_board", _explode)

    startup_env.pin_kanban_board_env()

    assert os.environ.get("BEAM_KANBAN_BOARD") == "preset"
