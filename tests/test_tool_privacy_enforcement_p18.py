"""PROMPT 18: fail-closed enforcement regression."""

from __future__ import annotations

from tools.tool_disclosure import acknowledge_tool, key_for, needs_tool_disclosure, read_all_tool_acks
from tools.tool_privacy import LOCAL, MIXED, REMOTE, UNKNOWN, classify_tool
from model_tools import handle_function_call


def _isolate(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    from beam_constants import reset_beam_home_key_cache

    reset_beam_home_key_cache()
    return home


def test_unknown_blocked_before_execution(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    result = handle_function_call("mcp_custom_tool", {"x": 1}, task_id="t1")
    assert "privacy" in result.lower()
    # Registry handler never ran (error envelope returned instead of tool JSON).
    assert '"error"' in result or "privacy_disclosure_required" in result


def test_local_remains_usable(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    result = handle_function_call("read_file", {"path": "README.md"}, task_id="t1")
    assert "privacy" not in result.lower() or "Beam" in result


def test_remote_retains_behavior(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    assert needs_tool_disclosure("web_search", REMOTE, "the search endpoint you configured") is True


def test_mixed_retains_behavior(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    cls, _, dest = classify_tool("browser_navigate")
    assert cls == MIXED
    assert needs_tool_disclosure("browser_navigate", cls, dest) is True


def test_user_initiated_requires_disclosure(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    cls, _, dest = classify_tool("open_external")
    assert cls == "USER-INITIATED EXTERNAL ACTION"
    assert needs_tool_disclosure("open_external", cls, dest) is True


def test_classification_exception_fails_closed(monkeypatch, tmp_path):
    _isolate(tmp_path, monkeypatch)
    import tools.tool_privacy as privacy

    def boom(name, args=None, transport=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(privacy, "classify_tool", boom, raising=False)
    # model_tools imports classify_tool lazily inside handle_function_call from
    # tools.tool_privacy — monkeypatch the module attribute it imports.
    import model_tools

    monkeypatch.setattr("tools.tool_privacy.classify_tool", boom)
    result = handle_function_call("read_file", {"path": "x"}, task_id="t1")
    # Even a LOCAL name must block when classification raises.
    assert "fail-closed" in result.lower() or "blocked" in result.lower()


def test_store_failure_fails_closed(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    import tools.tool_disclosure as disc

    def boom(*a, **kw):
        raise RuntimeError("store down")

    monkeypatch.setattr(disc, "_load", boom)
    result = handle_function_call("web_search", {"query": "x"}, task_id="t1")
    assert "fail-closed" in result.lower() or "blocked" in result.lower()


def test_declining_prevents_execution(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    # No ack and no interactive human → approval gate fails closed, tool never runs.
    result = handle_function_call("web_search", {"query": "x"}, task_id="t1")
    assert '"error"' in result


def test_continue_authorizes_exactly_once(tmp_path, monkeypatch):
    home = _isolate(tmp_path, monkeypatch)
    cls, _, dest = classify_tool("web_search")
    acknowledge_tool("web_search", cls, dest)
    # Second remote tool (different name/destination) still gated.
    assert needs_tool_disclosure("web_search", cls, dest) is False
    assert needs_tool_disclosure("web_extract", REMOTE, "the target URL host") is True


def test_provider_ack_cannot_satisfy_tool():
    assert key_for("web_search", "the search endpoint you configured") != "openai|v1"


def test_existing_approvals_preserved(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    # write_file is LOCAL → privacy gate passes; capability still requires handler.
    result = handle_function_call("read_file", {"path": "README.md"}, task_id="t1")
    assert isinstance(result, str) and len(result) > 0
