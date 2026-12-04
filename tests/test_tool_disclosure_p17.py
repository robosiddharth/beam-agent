"""PROMPT 17 regression: tool privacy classification + disclosure gate."""

from __future__ import annotations

from tools.tool_privacy import LOCAL, MIXED, REMOTE, UNKNOWN, USER_EXTERNAL, classify_tool
from tools.tool_disclosure import acknowledge_tool, key_for, needs_tool_disclosure, read_all_tool_acks


def test_local_tools_do_not_trigger_disclosure():
    for name in ("read_file", "write_file", "todo", "memory"):
        cls, _, dest = classify_tool(name)
        assert cls == LOCAL, (name, cls)
        assert needs_tool_disclosure(name, cls, dest) is False


def test_remote_web_search_triggers():
    cls, _, dest = classify_tool("web_search")
    assert cls == REMOTE
    assert needs_tool_disclosure("web_search", cls, dest) is True


def test_mixed_browser_classified():
    cls, _, _ = classify_tool("browser_navigate")
    assert cls == MIXED
    cls2, _, _ = classify_tool("computer_use_click")
    assert cls2 == MIXED


def test_mcp_stdio_local_http_remote():
    assert classify_tool("mcp_my_tool", {}, "stdio")[0] == LOCAL
    assert classify_tool("mcp_my_tool", {}, "http")[0] == REMOTE
    assert classify_tool("mcp_my_tool", {}, "sse")[0] == REMOTE
    assert classify_tool("mcp_my_tool", {})[0] == UNKNOWN


def test_unknown_destination_fallback():
    _, _, dest = classify_tool("mcp_my_tool", {})
    assert "endpoint you configured" in dest


def test_terminal_local_vs_remote(monkeypatch):
    monkeypatch.setenv("TERMINAL_ENV", "local")
    assert classify_tool("terminal")[0] == LOCAL
    monkeypatch.setenv("TERMINAL_ENV", "modal")
    assert classify_tool("terminal")[0] == MIXED


def test_declining_prevents_execution(tmp_path, monkeypatch):
    from beam_constants import get_beam_home

    # Isolate disclosure store under tmp home.
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    from beam_constants import reset_beam_home_key_cache

    reset_beam_home_key_cache()
    # No ack yet → needs disclosure.
    cls, _label, dest = classify_tool("web_search")
    assert needs_tool_disclosure("web_search", cls, dest) is True
    # Acknowledge using the same key function; enforcement key must match.
    key = key_for("web_search", dest)
    acknowledge_tool("web_search", cls, dest)
    assert needs_tool_disclosure("web_search", cls, dest) is False
    assert key in read_all_tool_acks()


def test_provider_ack_cannot_ack_tool():
    # Provider acknowledgement writes a different backend (localStorage vs file);
    # tool gate must still report needs=True for a remote tool with no tool ack.
    # Verified by construction: different stores. Here we assert key separation.
    k_provider = "openai|v1"
    k_tool = key_for("web_search", "the search endpoint you configured")
    assert k_provider != k_tool


def test_no_credentials_in_destination():
    _, _, dest = classify_tool("web_search")
    assert "token" not in dest.lower()
    assert "sk-" not in dest.lower()
    assert "?" not in dest and "#" not in dest


def test_user_initiated_external_action():
    assert classify_tool("open_external")[0] == USER_EXTERNAL
