"""Regression tests for BUG-20 (BEAM_SESSION_ID) and BUG-21 (BEAM_KANBAN_BOARD)."""

from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from agent import agent_init, conversation_compression
from agent import secret_scope as ss
from gateway import kanban_watchers_dispatcher as kwd
from gateway.session_context import _SESSION_ID, _UNSET, get_session_env, set_current_session_id


@pytest.fixture
def _isolate_session_env(monkeypatch):
    saved_ctx = _SESSION_ID.get()
    _SESSION_ID.set(_UNSET)
    monkeypatch.delenv("BEAM_SESSION_ID", raising=False)
    prev_mx = ss.is_multiplex_active()
    ss.set_multiplex_active(True)
    try:
        yield
    finally:
        ss.set_multiplex_active(prev_mx)
        _SESSION_ID.set(saved_ctx)


def test_set_current_session_id_does_not_mutate_environ_under_multiplex(_isolate_session_env):
    def _run(sid: str) -> tuple[str, str | None]:
        set_current_session_id(sid)
        return get_session_env("BEAM_SESSION_ID"), os.environ.get("BEAM_SESSION_ID")

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_run, ["sess-a", "sess-b", "sess-c", "sess-d"]))

    assert [r[0] for r in results] == ["sess-a", "sess-b", "sess-c", "sess-d"]
    assert all(r[1] is None for r in results)
    assert "BEAM_SESSION_ID" not in os.environ


def test_set_current_session_id_fails_closed_when_multiplex_probe_raises(monkeypatch, _isolate_session_env):
    def _boom():
        raise RuntimeError("multiplex probe failed")

    monkeypatch.setattr(ss, "is_multiplex_active", _boom)
    set_current_session_id("sess-fail-closed")
    assert get_session_env("BEAM_SESSION_ID") == "sess-fail-closed"
    assert "BEAM_SESSION_ID" not in os.environ


def test_publish_session_id_fallback_skips_environ_under_multiplex(monkeypatch, _isolate_session_env):
    import gateway.session_context as sc

    def _boom(_sid):
        raise RuntimeError("bridge unavailable")

    monkeypatch.setattr(sc, "set_current_session_id", _boom)
    agent_init._publish_session_id("sess-fallback")
    assert "BEAM_SESSION_ID" not in os.environ


def test_rebind_session_context_fallback_skips_environ_under_multiplex(monkeypatch, _isolate_session_env):
    import gateway.session_context as sc

    def _boom(_sid):
        raise RuntimeError("bridge unavailable")

    monkeypatch.setattr(sc, "set_current_session_id", _boom)
    conversation_compression._rebind_session_context("sess-compress")
    assert "BEAM_SESSION_ID" not in os.environ


def test_auto_decompose_tick_pins_board_without_mutating_environ(monkeypatch):
    import beam_cli
    from beam_cli import kanban_db as kb

    monkeypatch.delenv("BEAM_KANBAN_BOARD", raising=False)
    monkeypatch.setattr(kwd, "_board_slugs", lambda _kb: ["alpha", "beta"])

    seen = []

    def fake_list_triage_ids():
        seen.append(("list", kb._CURRENT_BOARD_OVERRIDE.get(), os.environ.get("BEAM_KANBAN_BOARD")))
        return ["t1"]

    def fake_decompose(task_id, author=None):
        seen.append(("decomp", kb._CURRENT_BOARD_OVERRIDE.get(), os.environ.get("BEAM_KANBAN_BOARD")))
        return SimpleNamespace(ok=True, fanout=False, child_ids=None, reason=None)

    fake = SimpleNamespace(list_triage_ids=fake_list_triage_ids, decompose_task=fake_decompose)
    monkeypatch.setitem(sys.modules, "beam_cli.kanban_decompose", fake)
    monkeypatch.setattr(beam_cli, "kanban_decompose", fake, raising=False)

    settings = kwd._DispatcherSettings(60.0, None, None, 2, 0, True, None, None)
    dispatcher = kwd._KanbanDispatcher(SimpleNamespace(DEFAULT_BOARD="default"), settings)
    assert dispatcher.auto_decompose_tick(5) == 2

    assert seen == [
        ("list", "alpha", None),
        ("decomp", "alpha", None),
        ("list", "beta", None),
        ("decomp", "beta", None),
    ]
    assert kb._CURRENT_BOARD_OVERRIDE.get() is None
    assert "BEAM_KANBAN_BOARD" not in os.environ
