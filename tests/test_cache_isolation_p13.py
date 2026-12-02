# Regression tests for PROMPT 13 P0 cache isolation (beam_constants._HOME_KEY_CACHE).

"""Deterministic, no-sleep coverage for profile/home isolation and TTL."""

from __future__ import annotations

import threading
from pathlib import Path

import beam_constants
from beam_constants import beam_home_key, reset_beam_home_key_cache


def _norm(resolved: Path) -> str:
    import os

    return os.path.normcase(str(resolved.resolve()))


def test_switching_homes_does_not_reuse_key(tmp_path):
    reset_beam_home_key_cache()
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir(); b.mkdir()
    assert beam_home_key(str(a)) == _norm(a)
    assert beam_home_key(str(b)) == _norm(b)
    assert beam_home_key(str(a)) != beam_home_key(str(b))


def test_profile_override_switch(tmp_path, monkeypatch):
    reset_beam_home_key_cache()
    a = tmp_path / "a"; b = tmp_path / "b"
    a.mkdir(); b.mkdir()
    token = beam_constants.set_beam_home_override(str(a))
    try:
        assert beam_home_key() == _norm(a)
        beam_constants.reset_beam_home_override(token)
        token = beam_constants.set_beam_home_override(str(b))
        assert beam_home_key() == _norm(b)
    finally:
        beam_constants.reset_beam_home_override(token)


def test_expired_entry_refreshes(tmp_path, monkeypatch):
    reset_beam_home_key_cache()
    home = tmp_path / "home"
    home.mkdir()
    first = beam_home_key(str(home))
    monkeypatch.setattr(beam_constants, "_HOME_KEY_CACHE_TTL_SECONDS", 0.0)
    # TTL 0 means every entry is stale on next call; must still return correct
    # resolved key (re-resolves rather than returning stale/empty).
    assert beam_home_key(str(home)) == first == _norm(home)


def test_reset_invalidates(tmp_path):
    a = tmp_path / "a"; a.mkdir()
    beam_home_key(str(a))
    reset_beam_home_key_cache()
    assert beam_constants._HOME_KEY_CACHE == {}
    # Recomputes after reset.
    assert beam_home_key(str(a)) == _norm(a)


def test_missing_home_not_cached(tmp_path):
    reset_beam_home_key_cache()
    missing = tmp_path / "missing"
    beam_home_key(str(missing))
    assert str(missing) not in beam_constants._HOME_KEY_CACHE
    missing.mkdir()
    # After creation, strict resolve must win (not the lenient fallback).
    assert beam_home_key(str(missing)) == _norm(missing)


def test_repeat_hit_avoids_reresolve(tmp_path, monkeypatch):
    reset_beam_home_key_cache()
    home = tmp_path / "home"; home.mkdir()
    calls = {"n": 0}
    orig_resolve = Path.resolve
    def counting_resolve(self, *a, **kw):
        calls["n"] += 1
        return orig_resolve(self, *a, **kw)
    monkeypatch.setattr(Path, "resolve", counting_resolve)
    beam_home_key(str(home))
    first_calls = calls["n"]
    assert first_calls >= 1
    beam_home_key(str(home))
    beam_home_key(str(home))
    assert calls["n"] == first_calls, "cache hits must not re-resolve"


def test_concurrent_access_consistent(tmp_path):
    reset_beam_home_key_cache()
    home = tmp_path / "home"; home.mkdir()
    results = []
    errors = []

    def worker():
        try:
            for _ in range(50):
                results.append(beam_home_key(str(home)))
        except Exception as exc:  # pragma: no cover - failing threads fail the test
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert set(results) == {_norm(home)}
    assert len(results) == 400
