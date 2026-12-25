"""GitHubSource file downloads: which host serves a skill's files."""

from unittest.mock import MagicMock

import httpx
import pytest

from tools.skills_hub_github import GitHubAuth, GitHubSource


@pytest.mark.parametrize("raw_status", [200, 404])
def test_pinned_file_comes_from_raw_and_spends_no_api_call(monkeypatch, raw_status):
    """Every file of a skill folder was one Contents API call: an anonymous user (60/h) could
    never install a skill with ~58+ files (remotion-best-practices: 143 calls, rate_limited).
    A pinned file now comes from raw.githubusercontent.com; a raw miss (private repo) still
    falls back to the API."""
    import tools.skills_hub as hub
    hosts = []

    def fake_get(url, **_kw):
        hosts.append(url.split("/")[2])
        ok = "raw.githubusercontent.com" not in url or raw_status == 200
        return httpx.Response(200 if ok else raw_status, content=b"body" if ok else b"")

    monkeypatch.setattr(hub, "_skills_hub_http_get", fake_get)
    auth = MagicMock(spec=GitHubAuth)
    auth.get_headers.return_value = {}
    assert GitHubSource(auth)._fetch_file_bytes("o/r", "s/a b.md", ref="c" * 40) == b"body"
    assert hosts == (["raw.githubusercontent.com"] if raw_status == 200
                     else ["raw.githubusercontent.com", "api.github.com"])


def test_unreachable_raw_host_falls_back_to_the_api_and_is_tried_once(monkeypatch):
    """A DNS-poisoned or NXDOMAIN raw.githubusercontent.com (api.github.com fine) raises
    SSRFConnectionBlocked, a ValueError the raw attempt did not catch: every install failed before
    the API fallback. A dropped-packet firewall costs a 15 s timeout per file, so stop after one."""
    import tools.skills_hub as hub
    from tools.url_safety import SSRFConnectionBlocked
    hosts = []

    def fake_get(url, **_kw):
        hosts.append(url.split("/")[2])
        if "raw.githubusercontent.com" in url:
            raise SSRFConnectionBlocked("DNS resolution failed for: raw.githubusercontent.com")
        return httpx.Response(200, content=b"body")

    monkeypatch.setattr(hub, "_skills_hub_http_get", fake_get)
    auth = MagicMock(spec=GitHubAuth)
    auth.get_headers.return_value = {}
    source = GitHubSource(auth)
    assert [source._fetch_file_bytes("o/r", f"s/{i}.md", ref="c" * 40) for i in range(3)] == [b"body"] * 3
    assert hosts == ["raw.githubusercontent.com"] + ["api.github.com"] * 3


def test_skills_hub_http_get_no_bare_fallback_and_blocks_redirect_override(monkeypatch):
    import tools.skills_hub as hub

    seen = []

    class _FakeClient:
        def get(self, url, **kwargs):
            seen.append((url, kwargs))
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})

    def _boom(*_a, **_kw):
        raise AssertionError("bare httpx.get fallback must not be called")

    monkeypatch.setattr(hub.httpx, "get", _boom)

    from contextlib import contextmanager

    @contextmanager
    def _fake_session():
        token = hub._skills_hub_http_client.set(_FakeClient())
        try:
            yield
        finally:
            hub._skills_hub_http_client.reset(token)

    monkeypatch.setattr(hub, "skills_hub_http_session", _fake_session)

    resp = hub._skills_hub_http_get("https://api.github.com/test", follow_redirects=True, timeout=5)
    assert resp.status_code == 302
    assert seen == [("https://api.github.com/test", {"follow_redirects": False, "timeout": 5})]


def test_github_get_persistent_401_retries_at_most_once(monkeypatch):
    import tools.skills_hub as hub

    calls = []

    def fake_get(url, **kwargs):
        calls.append(kwargs.get("headers", {}).get("Authorization"))
        assert kwargs.get("follow_redirects") is False
        return httpx.Response(401, content=b"unauthorized")

    monkeypatch.setattr(hub, "_skills_hub_http_get", fake_get)
    auth = MagicMock(spec=GitHubAuth)
    auth.get_headers.side_effect = [
        {"Authorization": "token bad-1"},
        {"Authorization": "token bad-2"},
        {"Authorization": "token bad-3"},
        {"Authorization": "token bad-4"},
    ]
    resp = GitHubSource(auth)._github_get("https://api.github.com/repos/o/r")
    assert resp is not None and resp.status_code == 401
    # Bounded fallback chain (#98725): initial + 2 retries (e.g. pat -> gh -> next/anon).
    assert calls == ["token bad-1", "token bad-2", "token bad-3"]
    assert auth.reject.call_args_list == [
        (("bad-1",),),
        (("bad-2",),),
    ]


def test_github_get_401_does_not_retry_same_rejected_token(monkeypatch):
    import tools.skills_hub as hub

    calls = []

    def fake_get(url, **kwargs):
        calls.append(kwargs.get("headers", {}).get("Authorization"))
        return httpx.Response(401, content=b"unauthorized")

    monkeypatch.setattr(hub, "_skills_hub_http_get", fake_get)
    auth = MagicMock(spec=GitHubAuth)
    auth.get_headers.return_value = {"Authorization": "token stuck"}
    resp = GitHubSource(auth)._github_get("https://api.github.com/repos/o/r")
    assert resp is not None and resp.status_code == 401
    assert calls == ["token stuck"]
    auth.reject.assert_called_once_with("stuck")
