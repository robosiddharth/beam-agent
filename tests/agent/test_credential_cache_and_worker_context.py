"""Regression tests for credential/token cache safety and worker ContextVar propagation."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from agent import anthropic_credentials as ac
from agent import azure_identity_adapter as azure_mod
from agent import bedrock_adapter as bedrock_mod
from agent.secret_scope import get_secret, reset_secret_scope, set_multiplex_active, set_secret_scope
from agent.secret_sources.base import FetchResult, SecretSource
from agent.secret_sources.registry import _fetch_with_timeout
from beam_cli import auth as auth_mod
from beam_cli import auth_oauth_grants as oauth_grants_mod
from beam_cli import auth_zai_kimi as zai_mod
from beam_cli import copilot_auth as copilot_mod
from beam_constants import get_beam_home, reset_beam_home_override, set_beam_home_override
from tools import approval_context
from tools import discord_tool
from tools import tts_tool
from tools import tts_tool_speaker
from tools import vision_tools
from tools.tv import tv_tool


def _bind_profile(home: Path, secret_value: str, session_id: str):
    """Install beam_home, secret_scope, and session_id ContextVars; return reset tokens."""
    t_home = set_beam_home_override(home)
    t_secret = set_secret_scope({"TEST_PROFILE_SECRET": secret_value}, profile_home=str(home))
    t_obs = approval_context.set_current_observability_context(session_id=session_id)
    return t_home, t_secret, t_obs


def _reset_profile(tokens) -> None:
    t_home, t_secret, t_obs = tokens
    approval_context.reset_current_observability_context(t_obs)
    reset_secret_scope(t_secret)
    reset_beam_home_override(t_home)


@pytest.fixture
def _multiplex_on():
    set_multiplex_active(True)
    try:
        yield
    finally:
        set_multiplex_active(False)


# ---------------------------------------------------------------------------
# Credential & client cache thread safety + profile isolation
# ---------------------------------------------------------------------------


def test_bedrock_concurrent_clients_isolated_by_profile_and_single_build(tmp_path, monkeypatch, _multiplex_on):
    home_a = tmp_path / "profile-a"
    home_b = tmp_path / "profile-b"
    home_a.mkdir()
    home_b.mkdir()
    bedrock_mod.reset_client_cache()

    calls: list[tuple[str, str]] = []
    calls_lock = threading.Lock()
    barrier = threading.Barrier(4)

    class _FakeSession:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def client(self, service, region_name):
            key_id = self.kwargs.get("aws_access_key_id", "")
            with calls_lock:
                calls.append((key_id, service))
            return SimpleNamespace(key_id=key_id, service=service, region=region_name)

    fake_boto3 = SimpleNamespace(Session=_FakeSession)
    monkeypatch.setattr(bedrock_mod, "_require_boto3", lambda: fake_boto3)

    results: dict[str, list[object]] = {"A": [], "B": []}
    results_lock = threading.Lock()

    def _worker(tag: str, home: Path, key_id: str) -> None:
        t_home = set_beam_home_override(home)
        t_secret = set_secret_scope(
            {"AWS_ACCESS_KEY_ID": key_id, "AWS_SECRET_ACCESS_KEY": f"secret-{key_id}"},
            profile_home=str(home),
        )
        try:
            barrier.wait(timeout=5)
            client = bedrock_mod._get_bedrock_runtime_client("us-east-1")
            with results_lock:
                results[tag].append(client)
        finally:
            reset_secret_scope(t_secret)
            reset_beam_home_override(t_home)

    threads = [
        threading.Thread(target=_worker, args=("A", home_a, "AKIA-A")),
        threading.Thread(target=_worker, args=("A", home_a, "AKIA-A")),
        threading.Thread(target=_worker, args=("B", home_b, "AKIA-B")),
        threading.Thread(target=_worker, args=("B", home_b, "AKIA-B")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    assert len(results["A"]) == 2 and len(results["B"]) == 2
    assert results["A"][0] is results["A"][1]
    assert results["B"][0] is results["B"][1]
    assert results["A"][0].key_id == "AKIA-A"
    assert results["B"][0].key_id == "AKIA-B"
    assert results["A"][0] is not results["B"][0]
    assert sorted(calls) == [("AKIA-A", "bedrock-runtime"), ("AKIA-B", "bedrock-runtime")]

    # Invalidating profile A must not evict profile B.
    t_home = set_beam_home_override(home_a)
    try:
        assert bedrock_mod.invalidate_runtime_client("us-east-1") is True
    finally:
        reset_beam_home_override(t_home)
    assert len(bedrock_mod._bedrock_clients_by_home) == 1
    bedrock_mod.reset_client_cache()


def test_bedrock_inference_profile_cache_isolated_by_home(tmp_path, monkeypatch, _multiplex_on):
    home_a = tmp_path / "profile-a"
    home_b = tmp_path / "profile-b"
    home_a.mkdir()
    home_b.mkdir()
    bedrock_mod.reset_client_cache()
    arn = "arn:aws:bedrock:us-east-1:123456789012:application-inference-profile/abc"

    def _fake_control_client(_region):
        home_name = get_beam_home().name
        return SimpleNamespace(
            get_inference_profile=lambda inferenceProfileIdentifier: {
                "models": [{"modelArn": f"arn:aws:bedrock:us-east-1::foundation-model/{home_name}"}]
            }
        )

    monkeypatch.setattr(bedrock_mod, "_get_bedrock_control_client", _fake_control_client)

    t_a = set_beam_home_override(home_a)
    try:
        res_a = bedrock_mod._resolve_inference_profile_model_id(arn)
    finally:
        reset_beam_home_override(t_a)

    t_b = set_beam_home_override(home_b)
    try:
        res_b = bedrock_mod._resolve_inference_profile_model_id(arn)
    finally:
        reset_beam_home_override(t_b)

    assert res_a.endswith("/profile-a")
    assert res_b.endswith("/profile-b")
    bedrock_mod.reset_client_cache()


def test_azure_concurrent_credentials_isolated_by_profile(tmp_path, monkeypatch, _multiplex_on):
    home_a = tmp_path / "azure-a"
    home_b = tmp_path / "azure-b"
    home_a.mkdir()
    home_b.mkdir()
    azure_mod.reset_credential_cache()

    created: list[str] = []
    created_lock = threading.Lock()
    barrier = threading.Barrier(4)

    class _FakeAI:
        @staticmethod
        def ClientSecretCredential(tenant, client, secret):
            with created_lock:
                created.append(client)
            return SimpleNamespace(tenant=tenant, client=client, secret=secret)

    monkeypatch.setattr(azure_mod, "_require_azure_identity", lambda: _FakeAI)
    cfg = azure_mod.EntraIdentityConfig()
    results: dict[str, list[object]] = {"A": [], "B": []}
    results_lock = threading.Lock()

    def _worker(tag: str, home: Path, client_id: str) -> None:
        t_home = set_beam_home_override(home)
        t_secret = set_secret_scope(
            {"AZURE_TENANT_ID": "t1", "AZURE_CLIENT_ID": client_id, "AZURE_CLIENT_SECRET": f"s-{client_id}"},
            profile_home=str(home),
        )
        try:
            barrier.wait(timeout=5)
            cred = azure_mod.build_credential(cfg)
            with results_lock:
                results[tag].append(cred)
        finally:
            reset_secret_scope(t_secret)
            reset_beam_home_override(t_home)

    threads = [
        threading.Thread(target=_worker, args=("A", home_a, "client-a")),
        threading.Thread(target=_worker, args=("A", home_a, "client-a")),
        threading.Thread(target=_worker, args=("B", home_b, "client-b")),
        threading.Thread(target=_worker, args=("B", home_b, "client-b")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    assert results["A"][0] is results["A"][1]
    assert results["B"][0] is results["B"][1]
    assert results["A"][0].client == "client-a"
    assert results["B"][0].client == "client-b"
    assert sorted(created) == ["client-a", "client-b"]
    azure_mod.reset_credential_cache()


def test_global_auth_store_cache_rejects_stale_store_after_concurrent_save(tmp_path, monkeypatch):
    global_path = tmp_path / "global" / "auth.json"
    global_path.parent.mkdir(parents=True)
    global_path.write_text(
        json.dumps({"version": 1, "providers": {"openai": {"api_key": "old"}}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(auth_mod, "_global_auth_file_path", lambda: global_path)
    with auth_mod._global_auth_store_cache_lock:
        auth_mod._global_auth_store_cache = None

    entered_load = threading.Event()
    allow_load_finish = threading.Event()
    orig_load = auth_mod._load_auth_store
    first = {"done": False}

    def _slow_load(path=None):
        if not first["done"]:
            first["done"] = True
            entered_load.set()
            allow_load_finish.wait(timeout=5)
            return {"version": 1, "providers": {"openai": {"api_key": "stale"}}}
        return orig_load(path)

    monkeypatch.setattr(auth_mod, "_load_auth_store", _slow_load)

    reader_result: list[dict] = []
    reader = threading.Thread(target=lambda: reader_result.append(auth_mod._load_global_auth_store()))
    reader.start()
    assert entered_load.wait(timeout=5)

    # Rotate on disk while reader is mid-load.
    auth_mod._save_auth_store(
        {"version": 1, "providers": {"openai": {"api_key": "fresh"}}},
        target_path=global_path,
    )
    allow_load_finish.set()
    reader.join(timeout=5)

    # Cache must NOT have been repopulated with the stale snapshot.
    assert auth_mod._global_auth_store_cache is None
    fresh = auth_mod._load_global_auth_store()
    assert fresh["providers"]["openai"]["api_key"] == "fresh"

    with auth_mod._global_auth_store_cache_lock:
        auth_mod._global_auth_store_cache = None


def test_copilot_exchange_concurrent_profiles_and_eviction(monkeypatch):
    with copilot_mod._cache_lock:
        copilot_mod._jwt_cache.clear()
        copilot_mod._exchange_failure_cache.clear()
    copilot_mod._invalidate_gh_cli_token_cache()

    monkeypatch.setattr(copilot_mod, "_load_jwt_from_disk", lambda _fp: None)
    monkeypatch.setattr(copilot_mod, "_save_jwt_to_disk", lambda *_a: None)
    monkeypatch.setattr(copilot_mod, "_probe_gh_cli_token", lambda: "gho_probed")

    exchange_calls: list[str] = []
    exchange_lock = threading.Lock()
    barrier = threading.Barrier(4)

    class _FakeResp:
        def __init__(self, body: bytes):
            self._body = body

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    def _fake_urlopen(req, timeout=None):
        auth_hdr = req.get_header("Authorization")
        with exchange_lock:
            exchange_calls.append(auth_hdr)
        token_val = f"tid={auth_hdr.split()[-1]}"
        return _FakeResp(json.dumps({"token": token_val, "expires_at": time.time() + 1800}).encode())

    monkeypatch.setattr(copilot_mod, "_urlopen_bounded", _fake_urlopen)

    out: dict[str, list[str]] = {"A": [], "B": []}
    out_lock = threading.Lock()

    def _worker(tag: str, raw: str) -> None:
        barrier.wait(timeout=5)
        api_tok, _exp, _url = copilot_mod.exchange_copilot_token(raw)
        with out_lock:
            out[tag].append(api_tok)

    threads = [
        threading.Thread(target=_worker, args=("A", "gho_profile_a")),
        threading.Thread(target=_worker, args=("A", "gho_profile_a")),
        threading.Thread(target=_worker, args=("B", "gho_profile_b")),
        threading.Thread(target=_worker, args=("B", "gho_profile_b")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    assert out["A"] == ["tid=gho_profile_a", "tid=gho_profile_a"]
    assert out["B"] == ["tid=gho_profile_b", "tid=gho_profile_b"]
    # Single-flight per token fingerprint: exactly one exchange per profile token.
    assert sorted(exchange_calls) == ["token gho_profile_a", "token gho_profile_b"]
    assert copilot_mod._try_gh_cli_token() == "gho_probed"

    copilot_mod.evict_cached_exchanged_token("gho_profile_a")
    assert copilot_mod._token_fingerprint("gho_profile_a") not in copilot_mod._jwt_cache
    assert copilot_mod._token_fingerprint("gho_profile_b") in copilot_mod._jwt_cache

    with copilot_mod._cache_lock:
        copilot_mod._jwt_cache.clear()
        copilot_mod._exchange_failure_cache.clear()
    copilot_mod._invalidate_gh_cli_token_cache()


def test_anthropic_dead_refresh_fingerprints_concurrent_distinct_dirs(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(ac, "_DEAD_REFRESH_TOKEN_FINGERPRINTS", set())
    monkeypatch.setattr(
        ac,
        "read_claude_code_credentials",
        lambda: {"accessToken": "old", "refreshToken": "rt-shared-dead", "expiresAt": 1},
    )
    dir_a = tmp_path / "cc-a"
    dir_b = tmp_path / "cc-b"
    dir_a.mkdir()
    dir_b.mkdir()
    barrier = threading.Barrier(2)

    def _dead(_rt, *, use_json=False):
        barrier.wait(timeout=5)
        raise ac.AnthropicOAuthError(400, "invalid_grant", "", what="refresh")

    monkeypatch.setattr(ac, "refresh_anthropic_oauth_pure", _dead)

    def _run(cfg_dir: Path):
        monkeypatch.setattr(ac, "claude_code_credentials_path", lambda: cfg_dir / ".credentials.json")
        return ac._refresh_oauth_token({"accessToken": "old", "refreshToken": "rt-shared-dead"})

    with caplog.at_level("WARNING", logger=ac.logger.name):
        t1 = threading.Thread(target=_run, args=(dir_a,))
        t2 = threading.Thread(target=_run, args=(dir_b,))
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)

    assert len(ac._DEAD_REFRESH_TOKEN_FINGERPRINTS) == 1
    assert sum(1 for r in caplog.records if r.levelname == "WARNING") == 1


def test_oauth_heal_clean_marks_keyed_by_profile_path(tmp_path, monkeypatch):
    root = tmp_path / "root"
    prof_a = tmp_path / "profiles" / "a"
    prof_b = tmp_path / "profiles" / "b"
    for d in (root, prof_a, prof_b):
        d.mkdir(parents=True)
    root_auth = root / "auth.json"
    root_auth.write_text(json.dumps({"version": 1, "providers": {}}), encoding="utf-8")

    monkeypatch.setattr(auth_mod, "_global_auth_file_path", lambda: root_auth)
    with oauth_grants_mod._oauth_heal_lock:
        oauth_grants_mod._oauth_heal_clean_marks.clear()

    for prof in (prof_a, prof_b):
        monkeypatch.setattr(auth_mod, "_auth_file_path", lambda p=prof: p / "auth.json")
        oauth_grants_mod._heal_forked_single_use_oauth_grants("openai-codex")

    with oauth_grants_mod._oauth_heal_lock:
        keys = set(oauth_grants_mod._oauth_heal_clean_marks.keys())
    assert (str((prof_a / "auth.json").resolve(strict=False)), "openai-codex") in keys
    assert (str((prof_b / "auth.json").resolve(strict=False)), "openai-codex") in keys
    assert len(keys) == 2

    with oauth_grants_mod._oauth_heal_lock:
        oauth_grants_mod._oauth_heal_clean_marks.clear()


def test_zai_probe_negative_cache_thread_safe(monkeypatch):
    with zai_mod._zai_probe_lock:
        zai_mod._zai_probe_failed_until.clear()
    monkeypatch.setattr(auth_mod, "_load_auth_store", lambda *_a, **_k: {"providers": {}})
    # _resolve_zai_base_url imports detect_zai_endpoint from the beam_cli.auth facade.
    monkeypatch.setattr(auth_mod, "detect_zai_endpoint", lambda _k: None)

    results = []
    lock = threading.Lock()
    barrier = threading.Barrier(4)

    def _worker(i: int):
        barrier.wait(timeout=5)
        url = zai_mod._resolve_zai_base_url(f"key-{i}", "https://default.example", "")
        with lock:
            results.append(url)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    assert results == ["https://default.example"] * 4
    with zai_mod._zai_probe_lock:
        assert len(zai_mod._zai_probe_failed_until) == 4
        zai_mod._zai_probe_failed_until.clear()


# ---------------------------------------------------------------------------
# Worker ContextVar isolation (beam_home, secret_scope, session_id)
# ---------------------------------------------------------------------------


def test_secret_sources_fetch_with_timeout_propagates_contextvars(tmp_path, _multiplex_on):
    captured: dict[str, str] = {}

    class _ProbeSource(SecretSource):
        name = "probe_ctx"
        shape = "bulk"

        def fetch(self, cfg, home_path):
            captured["home"] = str(get_beam_home())
            captured["secret"] = get_secret("TEST_PROFILE_SECRET")
            captured["session_id"] = approval_context._approval_session_id.get()
            return FetchResult()

    home = tmp_path / "profile-ctx"
    home.mkdir()
    tokens = _bind_profile(home, "sec-123", "sess-123")
    try:
        res = _fetch_with_timeout(_ProbeSource(), {}, home, {})
    finally:
        _reset_profile(tokens)

    assert res.ok
    assert captured == {
        "home": str(home),
        "secret": "sec-123",
        "session_id": "sess-123",
    }


def test_vision_cpu_executor_isolates_contextvars_across_concurrent_profiles(tmp_path, _multiplex_on):
    home_a = tmp_path / "vis-a"
    home_b = tmp_path / "vis-b"
    home_a.mkdir()
    home_b.mkdir()

    def _read_ctx(delay: float):
        time.sleep(delay)
        return (
            str(get_beam_home()),
            get_secret("TEST_PROFILE_SECRET"),
            approval_context._approval_session_id.get(),
        )

    async def _run_one(home: Path, secret: str, session_id: str, delay: float):
        tokens = _bind_profile(home, secret, session_id)
        try:
            return await vision_tools._run_encode_on_cpu_executor(_read_ctx, delay)
        finally:
            _reset_profile(tokens)

    async def _main():
        return await asyncio.gather(
            _run_one(home_a, "vis-sec-a", "vis-sess-a", 0.02),
            _run_one(home_b, "vis-sec-b", "vis-sess-b", 0.0),
            _run_one(home_a, "vis-sec-a", "vis-sess-a", 0.0),
            _run_one(home_b, "vis-sec-b", "vis-sess-b", 0.02),
        )

    results = asyncio.run(_main())
    assert results == [
        (str(home_a), "vis-sec-a", "vis-sess-a"),
        (str(home_b), "vis-sec-b", "vis-sess-b"),
        (str(home_a), "vis-sec-a", "vis-sess-a"),
        (str(home_b), "vis-sec-b", "vis-sess-b"),
    ]


def test_tts_speaker_pipelines_propagate_contextvars(tmp_path, monkeypatch, _multiplex_on):
    seen_sync: list[tuple[str, str, str]] = []
    seen_stream: list[tuple[str, str, str]] = []

    def _fake_tts(text, output_path=None):
        seen_sync.append((
            str(get_beam_home()),
            get_secret("TEST_PROFILE_SECRET"),
            approval_context._approval_session_id.get(),
        ))
        Path(output_path).write_bytes(b"ok")
        return json.dumps({"success": True, "file_path": output_path})

    monkeypatch.setattr(tts_tool, "text_to_speech_tool", _fake_tts)
    monkeypatch.setattr("tools.voice_mode.play_audio_file", lambda _p: None)

    home_a = tmp_path / "tts-a"
    home_b = tmp_path / "tts-b"
    home_a.mkdir()
    home_b.mkdir()

    stop = threading.Event()
    pipe = tts_tool_speaker._SyncSentencePipeline(stop)
    for home, secret, sid in ((home_a, "sa", "sess-a"), (home_b, "sb", "sess-b")):
        tokens = _bind_profile(home, secret, sid)
        try:
            pipe.speak("hello")
        finally:
            _reset_profile(tokens)
    pipe.close()

    assert seen_sync == [
        (str(home_a), "sa", "sess-a"),
        (str(home_b), "sb", "sess-b"),
    ]

    class _FakeStreamer:
        sample_rate = 16000
        channels = 1

        def stream(self, _text):
            seen_stream.append((
                str(get_beam_home()),
                get_secret("TEST_PROFILE_SECRET"),
                approval_context._approval_session_id.get(),
            ))
            yield b""

    playback = tts_tool_speaker._StreamerPlayback(_FakeStreamer(), stop)
    tokens = _bind_profile(home_a, "stream-sec", "stream-sess")
    try:
        playback.speak("hi")
    finally:
        _reset_profile(tokens)
    playback._prefetch_threads[-1].join(timeout=5)
    stop.set()
    playback._audio_queue.put(None)
    playback._worker.join(timeout=5)

    assert seen_stream == [(str(home_a), "stream-sec", "stream-sess")]


def test_discord_bg_detect_writes_caps_to_owning_profile_home(tmp_path, monkeypatch, _multiplex_on):
    discord_tool._reset_capability_cache()
    home_a = tmp_path / "disc-a"
    home_a.mkdir()
    saved = threading.Event()
    monkeypatch.setattr(
        discord_tool,
        "_fetch_capabilities",
        lambda _tok: {"has_members_intent": False, "has_message_content": True, "detected": True},
    )
    orig_save = discord_tool._save_caps_to_disk

    def _wrapped_save(token, caps):
        orig_save(token, caps)
        saved.set()

    monkeypatch.setattr(discord_tool, "_save_caps_to_disk", _wrapped_save)

    t_home = set_beam_home_override(home_a)
    try:
        discord_tool._detect_capabilities_nonblocking("tok-prof-a")
    finally:
        reset_beam_home_override(t_home)

    assert saved.wait(timeout=5)
    assert (home_a / "cache" / "discord_capabilities.json").exists()
    discord_tool._reset_capability_cache()


def test_tv_run_sync_propagates_contextvars(tmp_path, _multiplex_on):
    home = tmp_path / "tv-home"
    home.mkdir()

    async def _probe():
        return (
            str(get_beam_home()),
            get_secret("TEST_PROFILE_SECRET"),
            approval_context._approval_session_id.get(),
        )

    async def _outer():
        tokens = _bind_profile(home, "tv-sec", "tv-sess")
        try:
            return tv_tool._run_sync(_probe())
        finally:
            _reset_profile(tokens)

    assert asyncio.run(_outer()) == (str(home), "tv-sec", "tv-sess")


def test_tts_run_edge_tts_propagates_contextvars(tmp_path, monkeypatch, _multiplex_on):
    captured: dict[str, str] = {}

    async def _fake_edge(_text, _path, _cfg):
        captured["home"] = str(get_beam_home())
        captured["secret"] = get_secret("TEST_PROFILE_SECRET")
        captured["session_id"] = approval_context._approval_session_id.get()
        return _path

    monkeypatch.setattr(tts_tool, "_generate_edge_tts", _fake_edge)
    home = tmp_path / "edge-home"
    home.mkdir()
    tokens = _bind_profile(home, "edge-sec", "edge-sess")
    try:
        tts_tool._run_edge_tts("hi", str(tmp_path / "out.mp3"), {})
    finally:
        _reset_profile(tokens)

    assert captured == {
        "home": str(home),
        "secret": "edge-sec",
        "session_id": "edge-sess",
    }
