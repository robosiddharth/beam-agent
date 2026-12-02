"""PROMPT 21: redirect policy regression (pure helper, no browser)."""

from tools.browser_redirect_policy import (
    redirect_decision,
    resolve_redirect_destination,
    safe_destination_display,
)


def test_same_origin_allow():
    assert redirect_decision("https://example.com/a", "https://example.com/b")[0] == "allow"


def test_cross_origin_require():
    d, _ = redirect_decision("https://example.com/a", "https://evil.com/b")
    assert d == "require_ack"


def test_scheme_change_require():
    d, _ = redirect_decision("https://example.com/a", "http://example.com/a")
    assert d == "require_ack"


def test_port_change_require():
    d, _ = redirect_decision("https://example.com/a", "https://example.com:8443/a")
    assert d == "require_ack"


def test_default_port_elision():
    d, _ = redirect_decision("https://example.com/a", "https://example.com:443/b")
    assert d == "allow"


def test_internationalized_lowercase():
    d, _ = redirect_decision("https://EXAMPLE.COM/a", "https://example.com/b")
    assert d == "allow"


def test_relative_redirect_resolves():
    assert resolve_redirect_destination("https://example.com/dir/page", "/other") == "https://example.com/other"
    assert resolve_redirect_destination("https://example.com/dir/page", "other") == "https://example.com/dir/other"


def test_chain_evaluated_per_hop():
    d1, _ = redirect_decision("https://a.example/x", "https://b.example/y")
    d2, _ = redirect_decision("https://b.example/y", "https://c.example/z")
    assert d1 == d2 == "require_ack"


def test_safe_display_no_secrets():
    out = safe_destination_display("https://user:pass@evil.com/path?token=super_secret#frag")
    assert "super_secret" not in out
    assert "user" not in out
    assert "evil.com" in out
