"""Multiplexed tui_gateway handlers must not mutate process-global os.environ (BUG-10)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agent import secret_scope as ss
from beam_constants import reset_beam_home_override, set_beam_home_override
from tui_gateway import server


@pytest.fixture
def _multiplex(monkeypatch):
    from tools import browser_tool_cdp

    prev = ss.is_multiplex_active()
    ss.set_multiplex_active(True)
    monkeypatch.setattr(browser_tool_cdp, "_browser_cdp_by_profile", {})
    monkeypatch.setattr(server, "_yolo_by_profile", {})
    monkeypatch.setattr(server, "_voice_mode_by_profile", {})
    monkeypatch.setattr(server, "_voice_tts_by_profile", {})
    try:
        yield
    finally:
        ss.set_multiplex_active(prev)


def _with_profile(home: Path, fn):
    token = set_beam_home_override(home)
    try:
        return fn()
    finally:
        reset_beam_home_override(token)


def test_browser_connect_disconnect_isolated_under_multiplex(tmp_path, monkeypatch, _multiplex):
    from tools import browser_camofox, browser_tool_cdp, tool_backend_helpers

    monkeypatch.delenv("BROWSER_CDP_URL", raising=False)
    monkeypatch.setattr(server, "_cdp_http_reachable", lambda parsed, timeout=2.0: True)
    import tools.browser_tool_lifecycle as btl
    monkeypatch.setattr(btl, "cleanup_all_browsers", lambda: None)
    monkeypatch.setattr(browser_tool_cdp, "_resolve_cdp_override", lambda url: url)
    monkeypatch.setattr(browser_camofox, "_config_cdp_url", lambda: "")
    monkeypatch.setattr(tool_backend_helpers, "read_selection", lambda _kind: "camofox")

    home_a = tmp_path / "a"
    home_b = tmp_path / "b"
    home_a.mkdir()
    home_b.mkdir()

    resp = _with_profile(home_a, lambda: server._browser_connect("1", {"url": "http://127.0.0.1:9333"}))
    assert resp["result"]["connected"] is True
    assert "BROWSER_CDP_URL" not in os.environ
    assert _with_profile(home_a, server._resolve_browser_cdp_url) == "http://127.0.0.1:9333"
    assert _with_profile(home_b, server._resolve_browser_cdp_url) == ""
    assert _with_profile(home_a, browser_tool_cdp._get_cdp_override) == "http://127.0.0.1:9333"
    assert _with_profile(home_b, browser_tool_cdp._get_cdp_override) == ""
    assert _with_profile(home_a, browser_camofox.is_camofox_mode) is False
    assert _with_profile(home_b, browser_camofox.is_camofox_mode) is True

    _with_profile(home_a, lambda: server._browser_disconnect("2"))
    assert "BROWSER_CDP_URL" not in os.environ
    assert _with_profile(home_a, server._resolve_browser_cdp_url) == ""
    assert _with_profile(home_a, browser_tool_cdp._get_cdp_override) == ""
    assert _with_profile(home_a, browser_camofox.is_camofox_mode) is True


def test_yolo_no_session_isolated_under_multiplex(tmp_path, monkeypatch, _multiplex):
    monkeypatch.delenv("BEAM_YOLO_MODE", raising=False)
    home_a = tmp_path / "a"
    home_b = tmp_path / "b"
    home_a.mkdir()
    home_b.mkdir()

    resp_on = _with_profile(home_a, lambda: server._set_yolo("1", {}, "yolo", "on", None))
    assert resp_on["result"]["value"] == "1"
    assert "BEAM_YOLO_MODE" not in os.environ

    # Profile B toggles from its own default (False -> True), not A's state.
    resp_b = _with_profile(home_b, lambda: server._set_yolo("2", {}, "yolo", "", None))
    assert resp_b["result"]["value"] == "1"
    assert "BEAM_YOLO_MODE" not in os.environ

    resp_off = _with_profile(home_a, lambda: server._set_yolo("3", {}, "yolo", "off", None))
    assert resp_off["result"]["value"] == "0"
    assert "BEAM_YOLO_MODE" not in os.environ


def test_set_cwd_does_not_mutate_terminal_cwd_under_multiplex(tmp_path, monkeypatch, _multiplex):
    monkeypatch.delenv("TERMINAL_CWD", raising=False)
    monkeypatch.setattr(server, "_beam_home", tmp_path)
    monkeypatch.setattr(server, "_write_config_key", lambda key, val: None)
    work = tmp_path / "work"
    work.mkdir()

    resp = _with_profile(tmp_path, lambda: server._set_cwd("1", {}, "terminal.cwd", str(work), None))
    assert resp["result"]["cwd"] == str(work.resolve())
    assert "TERMINAL_CWD" not in os.environ


def test_voice_and_tts_isolated_under_multiplex(tmp_path, monkeypatch, _multiplex):
    monkeypatch.delenv("BEAM_VOICE", raising=False)
    monkeypatch.delenv("BEAM_VOICE_TTS", raising=False)
    monkeypatch.setattr(server, "_tts_lease_async", lambda lease, active: None)
    monkeypatch.setattr(server, "_tts_stream_stop", lambda **kw: None)

    home_a = tmp_path / "a"
    home_b = tmp_path / "b"
    home_a.mkdir()
    home_b.mkdir()

    _with_profile(home_a, lambda: server._voice_toggle_mode("1", {"action": "on"}))
    _with_profile(home_a, lambda: server._set_voice_tts(True))
    assert "BEAM_VOICE" not in os.environ
    assert "BEAM_VOICE_TTS" not in os.environ
    assert _with_profile(home_a, server._voice_mode_enabled) is True
    assert _with_profile(home_a, server._voice_tts_enabled) is True
    assert _with_profile(home_b, server._voice_mode_enabled) is False
    assert _with_profile(home_b, server._voice_tts_enabled) is False

    _with_profile(home_a, lambda: server._end_voice_chat(stop_loop=False, stop_tts=True))
    assert "BEAM_VOICE" not in os.environ
    assert "BEAM_VOICE_TTS" not in os.environ
    assert _with_profile(home_a, server._voice_mode_enabled) is False
    assert _with_profile(home_a, server._voice_tts_enabled) is False
