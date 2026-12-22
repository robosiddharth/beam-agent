"""Targeted regression tests for gateway turn slot atomicity, ContextVar propagation,
and background-task / closed-loop safety.
"""

from __future__ import annotations

import asyncio
import logging
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agent.secret_scope import (
    current_secret_scope_home,
    get_secret,
    reset_multiplex_context,
    set_multiplex_context,
)
from beam_constants import get_beam_home_override
from gateway.config import GatewayConfig, Platform, PlatformConfig
from gateway.platforms.event import MessageEvent, MessageType
from gateway.run import GatewayRunner, _AGENT_PENDING_SENTINEL, _profile_runtime_scope
from gateway.run_turn_runner import TurnRunner
from gateway.session import SessionSource, build_session_key
from gateway.session_context import (
    _UNSET,
    _VAR_MAP,
    get_session_env,
    scoped_current_session_id,
)
from gateway.turn_lease import SessionTurnLeaseRegistry


class _FakeAdapter:
    def __init__(self) -> None:
        self._pending_messages: dict = {}
        self._active_sessions: dict = {}
        self.sent: list = []

    async def send(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text))

    async def send_typing(self, chat_id, **kwargs):
        pass


def _make_runner() -> GatewayRunner:
    runner = object.__new__(GatewayRunner)
    runner.config = GatewayConfig(
        platforms={Platform.TELEGRAM: PlatformConfig(enabled=True, token="***")}
    )
    runner.adapters = {Platform.TELEGRAM: _FakeAdapter()}
    runner._sessions = {}
    runner._pending_messages = {}
    runner._pending_approvals = {}
    runner._voice_mode = {}
    runner._background_tasks = set()
    runner._draining = False
    runner._external_drain_active = False
    runner._restart_requested = False
    runner._restart_task_started = False
    runner._restart_detached = False
    runner._restart_via_service = False
    runner._restart_drain_timeout = 0.0
    runner._stop_task = None
    runner._exit_code = None
    runner._turn_leases = SessionTurnLeaseRegistry()
    runner._update_runtime_status = MagicMock()
    runner._is_user_authorized = lambda _source: True
    runner._persist_active_agents = MagicMock()
    runner._clear_durable_active_turn = AsyncMock()
    runner._run_post_turn_hooks = AsyncMock()
    runner.hooks = MagicMock()
    runner.hooks.emit = AsyncMock()
    runner.session_store = MagicMock()
    runner.delivery_router = MagicMock()
    return runner


def _make_event(text: str = "hello", chat_id: str = "12345", profile: str | None = None) -> MessageEvent:
    source = SessionSource(
        platform=Platform.TELEGRAM,
        chat_id=chat_id,
        chat_type="dm",
        user_id="u1",
        profile=profile,
    )
    return MessageEvent(text=text, message_type=MessageType.TEXT, source=source)


@pytest.fixture(autouse=True)
def _clean_session_vars():
    yield
    for var in _VAR_MAP.values():
        var.set(_UNSET)


# ---------------------------------------------------------------------------
# 1. Atomic turn slot claim & guaranteed release on crash / cancellation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_concurrent_same_session_messages_across_preclaim_await_do_not_overlap():
    """Two messages entering _handle_message before the slot is claimed must not both start a turn."""
    runner = _make_runner()
    event_a = _make_event(text="first")
    event_b = _make_event(text="second")
    session_key = build_session_key(event_a.source)

    both_in_lobby = asyncio.Event()
    release_lobby = asyncio.Event()
    lobby_entered = 0
    started_turns: list[tuple[str, int]] = []
    active_turns = 0
    max_overlap = 0
    busy_calls: list[str] = []

    async def _controlled_to_thread(fn, *args, **kwargs):
        nonlocal lobby_entered
        if fn == runner._is_telegram_topic_root_lobby:
            lobby_entered += 1
            if lobby_entered == 2:
                both_in_lobby.set()
            await release_lobby.wait()
            return False
        return fn(*args, **kwargs)

    async def _fake_agent_turn(self_inner, ev, src, qk, generation):
        nonlocal active_turns, max_overlap
        active_turns += 1
        max_overlap = max(max_overlap, active_turns)
        started_turns.append((ev.text, generation))
        try:
            await asyncio.sleep(0.02)
            return f"reply:{ev.text}"
        finally:
            active_turns -= 1

    async def _fake_busy(self_inner, ev, src, qk):
        busy_calls.append(ev.text)
        return "queued"

    with (
        patch("gateway.run_inbound.asyncio.to_thread", side_effect=_controlled_to_thread),
        patch.object(GatewayRunner, "_handle_message_with_agent", _fake_agent_turn),
        patch.object(GatewayRunner, "_hm_handle_running_session_message", _fake_busy),
    ):
        task_a = asyncio.create_task(runner._handle_message(event_a))
        task_b = asyncio.create_task(runner._handle_message(event_b))
        await asyncio.wait_for(both_in_lobby.wait(), timeout=2.0)
        release_lobby.set()
        results = await asyncio.wait_for(asyncio.gather(task_a, task_b), timeout=2.0)

    assert max_overlap == 1
    assert len(started_turns) == 1
    assert len(busy_calls) == 1
    assert sorted(results) == ["queued", f"reply:{started_turns[0][0]}"]
    assert not runner._is_session_running(session_key)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_exc", [RuntimeError("boom"), asyncio.CancelledError()])
async def test_turn_slot_and_lease_released_even_when_clear_durable_fails(failure_exc):
    """Slot and lease must still release in finally even if _clear_durable_active_turn raises."""
    runner = _make_runner()
    event = _make_event(text="crash")
    session_key = build_session_key(event.source)
    runner._clear_durable_active_turn = AsyncMock(side_effect=failure_exc)
    acquired_tokens = []

    async def _fake_agent_turn(self_inner, ev, src, qk, generation):
        token = await runner._turn_leases.acquire("sess-1", owner_key=qk, generation=generation, timeout=1.0)
        runner._session_state(qk).turn.lease_tokens[generation] = token
        acquired_tokens.append(token)
        assert runner._is_session_running(qk)
        raise RuntimeError("turn exploded")

    with patch.object(GatewayRunner, "_handle_message_with_agent", _fake_agent_turn):
        with pytest.raises(type(failure_exc)):
            await runner._handle_message(event)

    assert len(acquired_tokens) == 1
    assert acquired_tokens[0].released is True
    assert not runner._is_session_running(session_key)
    assert runner._session_state(session_key).turn.agent is None
    assert runner._session_state(session_key).turn.lease_tokens == {}


@pytest.mark.asyncio
async def test_turn_slot_released_after_turn_cancellation():
    """Cancelled turn clears its sentinel slot so a follow-up turn starts cleanly."""
    runner = _make_runner()
    event1 = _make_event(text="cancel me")
    event2 = _make_event(text="follow up")
    session_key = build_session_key(event1.source)
    entered = asyncio.Event()

    async def _fake_agent_turn(self_inner, ev, src, qk, generation):
        if ev.text == "cancel me":
            assert runner._session_state(qk).turn.agent is _AGENT_PENDING_SENTINEL
            entered.set()
            await asyncio.sleep(10)
        return "recovered"

    with patch.object(GatewayRunner, "_handle_message_with_agent", _fake_agent_turn):
        task1 = asyncio.create_task(runner._handle_message(event1))
        await asyncio.wait_for(entered.wait(), timeout=2.0)
        task1.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task1

        assert not runner._is_session_running(session_key)
        assert await runner._handle_message(event2) == "recovered"
        assert not runner._is_session_running(session_key)


# ---------------------------------------------------------------------------
# 2. ContextVar propagation & isolation across executor threads
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_concurrent_profiles_isolate_contextvars_inside_executor_threads(tmp_path):
    """Concurrent turns across two profiles keep isolated session_id, beam_home, and secret_scope."""
    runner = _make_runner()
    home_a = tmp_path / "profile-a"
    home_b = tmp_path / "profile-b"
    home_a.mkdir()
    home_b.mkdir()
    secret_a = {"OPENAI_API_KEY": "sk-profile-a"}
    secret_b = {"OPENAI_API_KEY": "sk-profile-b"}

    mux_token = set_multiplex_context(True)
    try:
        async def _run_profile_turn(name: str, home, secrets: dict, session_id: str, delay: float):
            with _profile_runtime_scope(home, secrets), scoped_current_session_id(session_id):
                tokens = set_session_vars_for_test(session_id=session_id, profile=name)
                try:
                    await asyncio.sleep(delay)

                    def _worker():
                        time.sleep(delay)
                        return {
                            "session_id": get_session_env("BEAM_SESSION_ID"),
                            "beam_home": get_beam_home_override(),
                            "secret_home": current_secret_scope_home(),
                            "api_key": get_secret("OPENAI_API_KEY"),
                        }

                    return await runner._run_in_executor_with_context(_worker)
                finally:
                    runner._clear_session_env(tokens)

        def set_session_vars_for_test(*, session_id: str, profile: str) -> list:
            from gateway.session_context import set_session_vars

            return set_session_vars(
                platform="telegram",
                chat_id=f"chat-{profile}",
                session_key=f"agent:{profile}:telegram:dm:chat-{profile}",
                session_id=session_id,
                profile=profile,
            )

        res_a, res_b = await asyncio.gather(
            _run_profile_turn("alpha", home_a, secret_a, "sess-alpha", 0.03),
            _run_profile_turn("beta", home_b, secret_b, "sess-beta", 0.01),
        )
    finally:
        reset_multiplex_context(mux_token)
        runner._shutdown_executor()

    assert res_a == {
        "session_id": "sess-alpha",
        "beam_home": str(home_a),
        "secret_home": str(home_a),
        "api_key": "sk-profile-a",
    }
    assert res_b == {
        "session_id": "sess-beta",
        "beam_home": str(home_b),
        "secret_home": str(home_b),
        "api_key": "sk-profile-b",
    }


@pytest.mark.asyncio
async def test_hmwa_prepare_turn_clears_session_env_on_cancel_and_none_text():
    """_hmwa_prepare_turn clears session ContextVars on CancelledError and message_text=None."""
    runner = _make_runner()
    event = _make_event(text="hi")
    session_entry = SimpleNamespace(
        session_key="agent:main:telegram:dm:12345",
        session_id="sess-1",
        created_at=time.time(),
        updated_at=time.time(),
        yolo=False,
        was_auto_reset=False,
        is_fresh_reset=False,
        last_prompt_tokens=0,
    )
    tokens_sentinel = ["tok-1"]
    runner._hmwa_open_session = AsyncMock(return_value=(False, False))
    runner._set_session_env = MagicMock(return_value=tokens_sentinel)
    runner._clear_session_env = MagicMock()
    runner._pinned_session_context_prompt = MagicMock(return_value="")
    runner._hmwa_acquire_turn_lease = AsyncMock()
    runner._mark_durable_active_turn = AsyncMock()
    runner.session_store.load_transcript = MagicMock(return_value=[])
    runner._hmwa_run_session_hygiene = AsyncMock(return_value=[])
    runner._hmwa_first_contact_notes = AsyncMock()
    runner._voice_channel_sidecar_note = MagicMock(return_value=None)

    # Case 1: CancelledError inside _prepare_profile_scoped_inbound_message_text
    runner._prepare_profile_scoped_inbound_message_text = AsyncMock(side_effect=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await runner._hmwa_prepare_turn(event, event.source, session_entry, session_entry.session_key, session_entry.session_key, 1)
    runner._clear_session_env.assert_called_once_with(tokens_sentinel)

    # Case 2: message_text is None
    runner._clear_session_env.reset_mock()
    runner._prepare_profile_scoped_inbound_message_text = AsyncMock(return_value=None)
    result, _ = await runner._hmwa_prepare_turn(
        event, event.source, session_entry, session_entry.session_key, session_entry.session_key, 1,
    )
    assert result is None
    runner._clear_session_env.assert_called_once_with(tokens_sentinel)


# ---------------------------------------------------------------------------
# 3. Background task retention & closed-loop safety
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_turn_process_watchers_retained_discarded_and_errors_logged(caplog):
    """Process watcher tasks are strongly referenced, discarded on completion, and exceptions logged."""
    runner = _make_runner()
    runner._drain_watch_notifications = AsyncMock()
    gate = asyncio.Event()

    async def _watcher_impl(watcher):
        await gate.wait()
        if watcher["fail"]:
            raise RuntimeError("watcher crashed")

    runner._run_process_watcher = _watcher_impl

    fake_registry = SimpleNamespace(
        pending_watchers=[{"fail": False}, {"fail": True}],
        completion_queue=MagicMock(),
    )
    with (
        patch("tools.process_registry.process_registry", fake_registry),
        caplog.at_level(logging.ERROR, logger="gateway.run"),
    ):
        await runner._hmwa_post_turn_hooks({}, {}, "done")
        # Both watcher tasks must be strongly tracked while running.
        assert len(runner._background_tasks) == 2
        gate.set()
        await asyncio.gather(*list(runner._background_tasks), return_exceptions=True)
        await asyncio.sleep(0)

    assert len(runner._background_tasks) == 0
    assert any("Process watcher task failed" in rec.message for rec in caplog.records)


@pytest.mark.asyncio
async def test_proxy_stream_task_cancelled_and_awaited_if_send_typing_cancelled():
    """Cancelling _run_agent_via_proxy during send_typing still cancels and awaits stream_task."""
    runner = _make_runner()
    runner._get_proxy_url = lambda: "http://proxy.invalid"
    runner._get_proxy_api_key = lambda: ""
    runner._is_session_run_current = lambda _k, _g: True
    runner._thread_metadata_for_source = lambda *_a, **_kw: None

    stream_started = asyncio.Event()
    stream_cancelled = False

    class _FakeConsumer:
        async def run(self):
            nonlocal stream_cancelled
            stream_started.set()
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                stream_cancelled = True
                raise

        def finish(self):
            pass

    runner._proxy_stream_consumer = lambda *_a, **_kw: _FakeConsumer()
    typing_entered = asyncio.Event()

    class _BlockingTypingAdapter(_FakeAdapter):
        async def send_typing(self, chat_id, **kwargs):
            typing_entered.set()
            await asyncio.sleep(10)

    runner.adapters = {Platform.TELEGRAM: _BlockingTypingAdapter()}
    source = _make_event().source

    task = asyncio.create_task(
        runner._run_agent_via_proxy(
            message="hi", context_prompt="", history=[], source=source, session_id="s1",
            session_key="k1", run_generation=1,
        )
    )
    await asyncio.wait_for(asyncio.gather(stream_started.wait(), typing_entered.wait()), timeout=2.0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert stream_cancelled is True


def test_event_callback_sync_closes_coroutine_when_loop_closed():
    """TurnRunner._event_callback_sync must close the emit coroutine cleanly on a closed loop."""
    import gc
    import warnings

    closed_loop = asyncio.new_event_loop()
    closed_loop.close()

    emitted = []

    async def _fake_emit(event_type, context):
        emitted.append((event_type, context))

    ctx = SimpleNamespace(_hooks_ref=SimpleNamespace(emit=_fake_emit), _loop_for_step=closed_loop)
    turn_runner = TurnRunner(object.__new__(GatewayRunner), ctx)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        turn_runner._event_callback_sync("test:evt", {"a": 1})
        gc.collect()

    assert emitted == []
    assert not any("never awaited" in str(w.message) for w in caught)


@pytest.mark.asyncio
async def test_first_contact_notes_fail_closed_under_multiplex_on_missing_home_env(monkeypatch):
    """Under multiplexing, missing home env in scope (or unscoped) must NOT leak os.environ."""
    from agent import secret_scope

    runner = _make_runner()
    runner.config.get_home_channel = MagicMock(return_value=None)
    runner._deliver_platform_notice = AsyncMock()
    source = _make_event(profile="secondary").source
    fake_async_store = SimpleNamespace(has_any_sessions=AsyncMock(return_value=True))

    monkeypatch.setenv("TELEGRAM_HOME_CHANNEL", "999999")
    mux_token = set_multiplex_context(True)
    scope_token = secret_scope.set_secret_scope({"OTHER_KEY": "1"})
    try:
        with (
            patch.object(GatewayRunner, "async_session_store", property(lambda _self: fake_async_store)),
            patch("gateway.run._home_target_env_var", return_value="TELEGRAM_HOME_CHANNEL"),
        ):
            await runner._hmwa_first_contact_notes(source, [], [], "hello")
    finally:
        secret_scope.reset_secret_scope(scope_token)
        reset_multiplex_context(mux_token)

    runner._deliver_platform_notice.assert_awaited_once()

    # Also fail closed when no scope is installed (UnscopedSecretError suppressed for home_env).
    runner._deliver_platform_notice.reset_mock()
    mux_token = set_multiplex_context(True)
    scope_token = secret_scope.set_secret_scope(None)
    try:
        with (
            patch.object(GatewayRunner, "async_session_store", property(lambda _self: fake_async_store)),
            patch("gateway.run._home_target_env_var", return_value="TELEGRAM_HOME_CHANNEL"),
            patch("gateway.run_turn.t", return_value="no home channel"),
        ):
            await runner._hmwa_first_contact_notes(source, [], [], "hello")
    finally:
        secret_scope.reset_secret_scope(scope_token)
        reset_multiplex_context(mux_token)

    runner._deliver_platform_notice.assert_awaited_once()


@pytest.mark.asyncio
async def test_first_contact_notes_reads_env_in_single_profile_mode(monkeypatch):
    """Single-profile mode keeps reading TELEGRAM_HOME_CHANNEL from os.environ."""
    from agent import secret_scope

    runner = _make_runner()
    runner.config.get_home_channel = MagicMock(return_value=None)
    runner._deliver_platform_notice = AsyncMock()
    source = _make_event().source
    fake_async_store = SimpleNamespace(has_any_sessions=AsyncMock(return_value=True))

    monkeypatch.setenv("TELEGRAM_HOME_CHANNEL", "999999")
    scope_token = secret_scope.set_secret_scope(None)
    try:
        with (
            patch.object(GatewayRunner, "async_session_store", property(lambda _self: fake_async_store)),
            patch("agent.secret_scope.is_multiplex_active", return_value=False),
            patch("agent.secret_scope.serves_routed_profile", return_value=False),
            patch("gateway.run._home_target_env_var", return_value="TELEGRAM_HOME_CHANNEL"),
        ):
            await runner._hmwa_first_contact_notes(source, [], [], "hello")
    finally:
        secret_scope.reset_secret_scope(scope_token)

    runner._deliver_platform_notice.assert_not_awaited()

