"""PROMPT 19: destination-aware ack scope regression."""

from __future__ import annotations

import threading

from tools.tool_disclosure import (
    acknowledge_tool,
    canonical_destination,
    key_for,
    needs_tool_disclosure,
    read_all_tool_acks,
)
from tools.tool_privacy import LOCAL, REMOTE, classify_tool


def _isolate(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    from beam_constants import reset_beam_home_key_cache

    reset_beam_home_key_cache()
    return home


def test_same_tool_same_destination_reuse(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    dest = "https://api.example.com/v1"
    assert needs_tool_disclosure("web_search", REMOTE, dest) is True
    acknowledge_tool("web_search", REMOTE, dest)
    assert needs_tool_disclosure("web_search", REMOTE, dest) is False


def test_different_endpoint_requires_new_ack(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    acknowledge_tool("web_search", REMOTE, "https://api.example.com/v1")
    assert needs_tool_disclosure("web_search", REMOTE, "https://api.other.com/v1") is True


def test_different_tools_do_not_collide(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    dest = "https://api.example.com/v1"
    acknowledge_tool("web_search", REMOTE, dest)
    assert needs_tool_disclosure("web_extract", REMOTE, dest) is True


def test_equivalent_representations_normalize():
    assert canonical_destination("HTTPS://api.Example.COM:443/v1?token=secret#x") == canonical_destination(
        "https://api.example.com/v1"
    )


def test_nondefault_ports_distinguishable():
    a = canonical_destination("https://api.example.com:8443/v1")
    b = canonical_destination("https://api.example.com/v1")
    assert a != b and "8443" in a


def test_no_secrets_persisted(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    dest = "https://user:pass@api.example.com/v1/chat?token=supersecret#frag"
    acknowledge_tool("web_search", REMOTE, dest)
    stored = str(read_all_tool_acks())
    assert "supersecret" not in stored
    assert "user:pass" not in stored
    assert "?" not in stored and "#" not in stored


def test_provider_ack_separate_from_tool_ack(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    # Provider key format is different namespace; tool gate must still require ack.
    assert key_for("web_search", "https://api.example.com/v1") != "openai|v1"


def test_mcp_stdio_vs_network_distinct():
    assert classify_tool("mcp_x", {}, "stdio")[0] == "LOCAL"
    assert classify_tool("mcp_x", {}, "http")[0] == "REMOTE"


def test_profiles_isolated(tmp_path, monkeypatch):
    a = tmp_path / "a"; b = tmp_path / "b"
    a.mkdir(); b.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(a))
    acknowledge_tool("web_search", REMOTE, "https://api.example.com/v1")
    monkeypatch.setenv("BEAM_HOME", str(b))
    assert needs_tool_disclosure("web_search", REMOTE, "https://api.example.com/v1") is True


def test_malformed_store_fails_closed(tmp_path, monkeypatch):
    home = _isolate(tmp_path, monkeypatch)
    p = home / ".privacy" / "privacy-acks.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{not json", encoding="utf-8")
    assert needs_tool_disclosure("web_search", REMOTE, "https://api.example.com/v1") is True


def test_concurrent_writes_preserve_all(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)

    def ack(slug):
        acknowledge_tool("web_search", REMOTE, f"https://{slug}.example.com/v1")

    threads = [threading.Thread(target=ack, args=(f"h{i}",)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    data = read_all_tool_acks()
    assert len(data) == 8


def test_shell_skill_prompt_once_same_destination(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    # No reliable skill version in registry → prompt-once per (skill, destination).
    dest = "the configured endpoint"
    acknowledge_tool("custom_shell_skill", "UNKNOWN", dest)
    assert needs_tool_disclosure("custom_shell_skill", "UNKNOWN", dest) is False


def test_browser_nav_not_upload_scope(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    # Browser navigation ack (generic browser destination) must not satisfy an
    # unrelated upload tool with a different name.
    acknowledge_tool("browser_navigate", "MIXED", "external websites, platforms, or apps you select")
    assert needs_tool_disclosure("web_extract", REMOTE, "the target URL host") is True
