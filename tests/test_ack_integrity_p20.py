"""PROMPT 20: multi-process + browser scope + skill expiry."""

from __future__ import annotations

import multiprocessing as mp
import time

from tools.tool_disclosure import acknowledge_tool, key_for, needs_tool_disclosure, read_all_tool_acks
from tools.tool_privacy import classify_tool
from model_tools import handle_function_call


def _child_ack(home: str, slug: str):
    import os

    os.environ["BEAM_HOME"] = home
    acknowledge_tool("web_search", "REMOTE", f"https://{slug}.example.com/v1")


def test_multiprocess_concurrent_writes_preserve_all(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    from beam_constants import reset_beam_home_key_cache

    reset_beam_home_key_cache()
    ctx = mp.get_context("spawn")
    workers = [ctx.Process(target=_child_ack, args=(str(home), f"h{i}")) for i in range(4)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(timeout=20)
        assert w.exitcode == 0
    data = read_all_tool_acks()
    assert len(data) == 4


def test_lock_timeout_fails_closed(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))

    import tools.tool_disclosure as disc

    # Simulate lock failure by making skill_file_lock raise.
    class Boom:
        def __enter__(self):
            raise RuntimeError("lock down")

        def __exit__(self, *a):
            return False

    monkeypatch.setattr("tools.skill_usage.skill_file_lock", lambda lock: Boom())
    # needs should still be True (fail-closed: no crash, no auto-ack).
    assert needs_tool_disclosure("web_search", "REMOTE", "https://api.example.com/v1") is True


def test_skill_unknown_expires_after_24h(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    acknowledge_tool("custom_shell_skill", "UNKNOWN", "the configured endpoint")
    assert needs_tool_disclosure("custom_shell_skill", "UNKNOWN", "the configured endpoint") is False
    # Backdate the record beyond 24h.
    import json
    from tools.tool_disclosure import _path

    p = _path()
    data = json.loads(p.read_text(encoding="utf-8"))
    for k in list(data):
        data[k]["ts"] = time.time() - 25 * 60 * 60
    p.write_text(json.dumps(data), encoding="utf-8")
    assert needs_tool_disclosure("custom_shell_skill", "UNKNOWN", "the configured endpoint") is True


def test_browser_origin_reuse_same_origin_different_path(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    cls, _, dest = classify_tool("browser_navigate", {"url": "https://example.com/page1?x=1"})
    acknowledge_tool("browser_navigate", cls, dest)
    # Same origin, different path reuses ack.
    cls2, _, dest2 = classify_tool("browser_navigate", {"url": "https://example.com/other?y=2"})
    assert dest == dest2
    assert needs_tool_disclosure("browser_navigate", cls2, dest2) is False


def test_browser_different_origin_new_ack(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    cls, _, dest = classify_tool("browser_navigate", {"url": "https://example.com/a"})
    acknowledge_tool("browser_navigate", cls, dest)
    cls2, _, dest2 = classify_tool("browser_navigate", {"url": "https://evil.com/a"})
    assert dest != dest2
    assert needs_tool_disclosure("browser_navigate", cls2, dest2) is True


def test_browser_upload_separate_from_navigation(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    cls, _, dest = classify_tool("browser_navigate", {"url": "https://example.com"})
    acknowledge_tool("browser_navigate", cls, dest)
    # Same tool name with upload capability must need a new ack via scope.
    from tools.tool_disclosure import key_for as _k

    assert key_for("browser_navigate", dest, "navigation") != key_for("browser_navigate", dest, "upload")
    # Navigation ack alone does not satisfy upload-scope check (scope differs).
    assert needs_tool_disclosure("browser_navigate", cls, dest, "upload") is True


def test_unknown_blocked_e2e(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    result = handle_function_call("mcp_custom_tool", {"x": 1}, task_id="t1")
    assert "privacy" in result.lower()
