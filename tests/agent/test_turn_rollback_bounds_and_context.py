"""Regression tests for turn rollback consistency, bounded recovery loops, and
ContextVar propagation/cleanup in background compression and subagent workers."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from agent.context_compressor import _DB_PERSISTED_MARKER
from agent.conversation_compression import (
    _CompressionActivityHeartbeat,
    _CompressionLockLeaseRefresher,
)
from agent.secret_scope import (
    current_secret_scope,
    reset_secret_scope,
    set_secret_scope,
)
from agent.subagent_lifecycle import (
    _REGISTRY,
    SubagentLaunchRequest,
    SubagentLifecycleService,
    SubagentState,
)
from agent.turn_api_error import handle_api_error
from agent.turn_response_check import retry_invalid_response
from agent.turn_response_intake import normalize_model_response
from agent.turn_retry_state import MAX_RECOVERY_CONTINUES, TurnRetryState
from agent.turn_tool_round import run_tool_round
from agent.turn_tool_validation import (
    _MAX_INVALID_JSON_RECOVERY_ROUNDS,
    validate_tool_calls,
)
from agent.turn_truncation import recover_from_truncation
from beam_constants import (
    get_beam_home_override,
    reset_beam_home_override,
    set_beam_home_override,
)
from beam_state import SessionDB
from gateway.session_context import get_session_env, scoped_current_session_id


def _tc(call_id: str, name: str = "web_search", arguments: str = "{}"):
    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def _minimal_agent(**overrides):
    agent = SimpleNamespace(
        model="test-model",
        provider="openrouter",
        base_url="https://openrouter.ai/api/v1",
        api_key="test-key",
        api_mode="chat_completions",
        session_id="sess-test",
        platform="cli",
        log_prefix="",
        quiet_mode=True,
        verbose_logging=False,
        valid_tool_names={"web_search"},
        tools=[],
        _fallback_index=0,
        _fallback_chain=[],
        _interrupt_requested=False,
        _invalid_tool_retries=0,
        _invalid_json_retries=0,
        _invalid_json_recovery_rounds=0,
        _incomplete_scratchpad_retries=0,
        _codex_incomplete_retries=0,
        _codex_reasoning_only_streak=0,
        _post_tool_empty_retried=False,
        _dropped_toolcall_retries=0,
        _thinking_prefill_retries=0,
        _empty_content_retries=0,
        _last_content_with_tools=None,
        _last_content_tools_all_housekeeping=False,
        _mute_post_response=False,
        _last_persistence_error_cause=None,
        _incremental_persistence_failed=False,
        _tool_guardrail_halt_decision=None,
        _session_messages=None,
        _vprint=lambda *a, **k: None,
        _buffer_vprint=lambda *a, **k: None,
        _buffer_diagnostic_status=lambda *a, **k: None,
        _emit_diagnostic_status=lambda *a, **k: None,
        _flush_status_buffer=lambda *a, **k: None,
        _emit_interim_assistant_message=lambda *a, **k: None,
        _cleanup_task_resources=lambda *a, **k: None,
        _persist_session=MagicMock(),
        _flush_messages_to_session_db=MagicMock(return_value=True),
        _execute_tool_calls=MagicMock(),
        _uniquify_tool_call_ids=lambda *a, **k: None,
        _repair_tool_call=lambda name: None,
        _deduplicate_tool_calls=lambda tcs: tcs,
        _cap_delegate_task_calls=lambda tcs: tcs,
        _has_content_after_think_block=lambda text: bool(text),
        _strip_think_blocks=lambda text: text,
        _should_emit_quiet_tool_messages=lambda: False,
        _has_stream_consumers=lambda: False,
        _interim_assistant_visible_text=lambda msg: "",
        _build_assistant_message=lambda msg, finish_reason: {
            "role": "assistant",
            "content": getattr(msg, "content", "") or "",
            "finish_reason": finish_reason,
            **(
                {
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in msg.tool_calls
                    ]
                }
                if getattr(msg, "tool_calls", None)
                else {}
            ),
        },
        _get_messages_up_to_last_assistant=lambda msgs: next(
            (msgs[:i] for i in range(len(msgs) - 1, -1, -1) if msgs[i].get("role") == "assistant"),
            list(msgs),
        ),
        _touch_activity=lambda *a, **k: None,
        _invoke_api_request_error_hook=lambda *a, **k: None,
        _extract_api_error_context=lambda err: {},
        _clean_error_message=lambda msg: msg,
        _summarize_api_error=lambda err: str(err),
        _client_log_context=lambda: "",
        _has_pending_fallback=lambda: False,
        _try_activate_fallback=lambda *a, **k: False,
        _try_recover_primary_transport=lambda *a, **k: False,
        _dump_api_request_debug=lambda *a, **k: None,
        _is_openrouter_url=lambda: False,
        _auto_recovery_cycles=0,
        stream_delta_callback=None,
        thinking_callback=None,
        tool_progress_callback=None,
        context_compressor=SimpleNamespace(context_length=128_000),
    )
    for k, v in overrides.items():
        setattr(agent, k, v)
    return agent


# ---------------------------------------------------------------------------
# 1. Transcript rollback / persistence consistency
# ---------------------------------------------------------------------------


def test_run_tool_round_rolls_back_orphaned_tool_calls_on_persist_failure():
    """Failed pre-execution persist must not leave orphaned tool_calls in memory or SQLite."""
    agent = _minimal_agent(
        _flush_messages_to_session_db=MagicMock(return_value=False),
        _emit_interim_assistant_message=MagicMock(),
    )
    messages = [{"role": "user", "content": "run search"}]
    assistant_message = SimpleNamespace(
        content="Let me search.",
        tool_calls=[_tc("c1", "web_search"), _tc("c2", "nonexistent_tool")],
    )

    verdict = run_tool_round(
        agent,
        assistant_message=assistant_message,
        finish_reason="tool_calls",
        messages=messages,
        conversation_history=[],
        api_call_count=1,
        effective_task_id="t1",
        user_message="run search",
        system_message="sys",
        active_system_prompt="sys",
        compression_attempts=0,
        max_compression_attempts=3,
        final_response=None,
        failed=False,
        _turn_exit_reason="unknown",
        truncated_tool_call_retries=0,
        current_turn_user_idx=0,
    )

    assert verdict.action == "break"
    assert verdict.failed is True
    assert verdict._turn_exit_reason == "session_persistence_failed"
    assert messages == [{"role": "user", "content": "run search"}]
    agent._execute_tool_calls.assert_not_called()
    agent._emit_interim_assistant_message.assert_not_called()


def test_incomplete_scratchpad_rollback_persists_rolled_back_not_unrolled():
    """Persisted transcript must match returned rolled_back_messages (no unrolled assistant row)."""
    persisted_snapshots = []
    agent = _minimal_agent(
        _incomplete_scratchpad_retries=2,
        _persist_session=lambda msgs, hist=None: persisted_snapshots.append(list(msgs)),
    )
    messages = [
        {"role": "user", "content": "q", _DB_PERSISTED_MARKER: True},
        {
            "role": "assistant",
            "content": "partial",
            "tool_calls": [{"id": "orphan", "type": "function", "function": {"name": "web_search", "arguments": "{}"}}],
        },
    ]
    raw_resp = SimpleNamespace(content="<REASONING_SCRATCHPAD>unclosed", finish_reason="stop", tool_calls=None)
    transport = SimpleNamespace(normalize_response=lambda r: r)
    agent._get_transport = lambda: transport

    verdict = normalize_model_response(
        agent,
        response=raw_resp,
        messages=messages,
        api_messages=messages,
        conversation_history=[],
        api_call_count=1,
        api_duration=0.1,
        api_start_time=0.0,
        api_request_id="req-1",
        effective_task_id="t1",
        turn_id="turn-1",
    )

    assert verdict.action == "return"
    assert len(persisted_snapshots) == 1
    assert persisted_snapshots[0] == verdict.result["messages"]
    assert all(not m.get("tool_calls") for m in persisted_snapshots[0])


def test_incomplete_scratchpad_rollback_keeps_already_persisted_assistant_rows(tmp_path: Path):
    """Rollback must not drop durable SQLite rows from in-memory result['messages']."""
    db = SessionDB(db_path=tmp_path / "state.db")
    try:
        db.create_session("sess-durable-rb", source="cli", model="test-model")
        persisted_snapshots = []
        agent = _minimal_agent(
            session_id="sess-durable-rb",
            _incomplete_scratchpad_retries=2,
            _persist_session=lambda msgs, hist=None: persisted_snapshots.append(list(msgs)),
        )
        messages = [
            {"role": "user", "content": "q", _DB_PERSISTED_MARKER: True},
            {"role": "assistant", "content": "done before", _DB_PERSISTED_MARKER: True},
        ]
        raw_resp = SimpleNamespace(content="<REASONING_SCRATCHPAD>unclosed", finish_reason="stop", tool_calls=None)
        agent._get_transport = lambda: SimpleNamespace(normalize_response=lambda r: r)

        verdict = normalize_model_response(
            agent,
            response=raw_resp,
            messages=messages,
            api_messages=messages,
            conversation_history=[],
            api_call_count=2,
            api_duration=0.1,
            api_start_time=0.0,
            api_request_id="req-2",
            effective_task_id="t1",
            turn_id="turn-1",
        )

        assert verdict.action == "return"
        assert persisted_snapshots[0] == messages
        assert verdict.result["messages"] == messages
    finally:
        db.close()


def test_truncation_rollback_persists_exact_rolled_back_messages():
    """recover_from_truncation rollback must persist the rolled-back list, not unrolled tail."""
    persisted_snapshots = []
    agent = _minimal_agent(
        api_mode="unsupported_mode",
        _persist_session=lambda msgs, hist=None: persisted_snapshots.append(list(msgs)),
    )
    messages = [
        {"role": "user", "content": "q", _DB_PERSISTED_MARKER: True},
        {
            "role": "assistant",
            "content": "unpersisted draft",
            "tool_calls": [{"id": "c-unpersisted", "type": "function", "function": {"name": "web_search", "arguments": "{}"}}],
        },
    ]
    raw_resp = SimpleNamespace(content="truncated", finish_reason="length", tool_calls=None, id="r1")
    agent._get_transport = lambda: SimpleNamespace(normalize_response=lambda r: r)

    verdict = recover_from_truncation(
        agent,
        raw_resp,
        "length",
        TurnRetryState(),
        messages=messages,
        conversation_history=[],
        api_kwargs={},
        api_call_count=1,
        effective_task_id="t1",
        current_turn_user_idx=0,
        length_continue_retries=0,
        truncated_response_parts=[],
        truncated_tool_call_retries=0,
        retry_count=0,
        compression_attempts=0,
    )

    assert verdict.action == "return"
    assert len(persisted_snapshots) == 1
    assert persisted_snapshots[0] == verdict.result["messages"]
    assert verdict.result["messages"] == [{"role": "user", "content": "q", _DB_PERSISTED_MARKER: True}]
    assert verdict.messages == verdict.result["messages"]


# ---------------------------------------------------------------------------
# 2. Bounded retry / recovery loops
# ---------------------------------------------------------------------------


def test_validate_tool_calls_bounds_repeated_invalid_json_recovery_rounds():
    """Repeated malformed (non-truncated) JSON arguments must terminate instead of resetting forever."""
    agent = _minimal_agent()
    messages = [{"role": "user", "content": "search"}]
    max_calls = (_MAX_INVALID_JSON_RECOVERY_ROUNDS + 1) * 3
    verdict = None
    calls = 0

    for _ in range(max_calls + 5):
        calls += 1
        assistant_message = SimpleNamespace(
            content="",
            tool_calls=[_tc(f"c{calls}", "web_search", "{bad json}")],
        )
        verdict = validate_tool_calls(
            agent,
            assistant_message,
            "tool_calls",
            messages=messages,
            conversation_history=[],
            api_call_count=calls,
            effective_task_id="t1",
        )
        if verdict.action == "return":
            break

    assert verdict is not None and verdict.action == "return"
    assert calls == max_calls
    assert verdict.result["completed"] is False
    assert verdict.result["partial"] is True
    assert "invalid json" in verdict.result["error"].lower()


def test_per_turn_reset_clears_invalid_json_recovery_rounds():
    """Turn-start state reset must clear _invalid_json_recovery_rounds so Turn 1 cannot abort Turn 2."""
    from agent.turn_context import _reset_per_turn_agent_state

    agent = SimpleNamespace(
        api_mode="anthropic_messages",
        _compression_warning=None,
        max_iterations=10,
        _invalid_json_recovery_rounds=2,
        _tool_guardrails=SimpleNamespace(reset_for_turn=lambda: None),
        _memory_store=SimpleNamespace(reset_consolidation_failures=lambda: None),
    )
    _reset_per_turn_agent_state(agent)
    assert agent._invalid_json_recovery_rounds == 0


def test_handle_api_error_caps_non_incrementing_recovery_continues():
    """Even if recovery keeps returning True, retry loop cannot bypass retry_count forever."""
    agent = _minimal_agent()
    retry = TurnRetryState()
    messages = [{"role": "user", "content": "hi"}]
    err = RuntimeError("transient boom")

    with (
        patch("agent.turn_api_error.recover_before_classification", return_value=(True, "sys")),
    ):
        for _ in range(MAX_RECOVERY_CONTINUES):
            v = handle_api_error(
                agent,
                api_error=err,
                _retry=retry,
                thinking_spinner=None,
                messages=messages,
                api_messages=messages,
                api_kwargs={},
                system_message="sys",
                active_system_prompt="sys",
                conversation_history=[],
                approx_tokens=10,
                retry_count=0,
                max_retries=1,
                compression_attempts=0,
                max_compression_attempts=3,
                api_call_count=1,
                api_request_id="req",
                api_start_time=time.time(),
                effective_task_id="t1",
                turn_id="turn-1",
            )
            assert v.action == "continue"
            assert v.retry_count == 0

        # Once recovery_continues hits MAX_RECOVERY_CONTINUES, the next error MUST
        # fall through to normal retry_count handling and terminate at max_retries=1.
        with patch("agent.turn_api_error.recover_after_classification", return_value=(False, False)):
            exhausted = handle_api_error(
                agent,
                api_error=err,
                _retry=retry,
                thinking_spinner=None,
                messages=messages,
                api_messages=messages,
                api_kwargs={},
                system_message="sys",
                active_system_prompt="sys",
                conversation_history=[],
                approx_tokens=10,
                retry_count=0,
                max_retries=1,
                compression_attempts=0,
                max_compression_attempts=3,
                api_call_count=1,
                api_request_id="req",
                api_start_time=time.time(),
                effective_task_id="t1",
                turn_id="turn-1",
            )

    assert exhausted.action == "return"
    assert exhausted.result["failed"] is True
    assert retry.recovery_continues == MAX_RECOVERY_CONTINUES


def test_retry_invalid_response_caps_codex_soft_failure_pool_continues():
    """Repeated codex soft-failure pool recoveries must stop bypassing retry_count at the cap."""
    agent = _minimal_agent(
        api_mode="codex_responses",
        _recover_with_credential_pool=lambda **k: (True, False),
    )
    retry = TurnRetryState(recovery_continues=MAX_RECOVERY_CONTINUES)
    soft = SimpleNamespace(
        reason=SimpleNamespace(value="rate_limit"),
        is_auth=False,
        billing_unverified=False,
    )
    # Use real FailoverReason.rate_limit so the check matches.
    from agent.error_classifier import FailoverReason

    soft.reason = FailoverReason.rate_limit
    with patch("agent.turn_recovery.classify_codex_soft_failure", return_value=(soft, {})):
        v = retry_invalid_response(
            agent,
            response=SimpleNamespace(status="failed", error=None),
            error_details=["response.status=failed"],
            _retry=retry,
            thinking_spinner=None,
            messages=[{"role": "user", "content": "hi"}],
            api_messages=[{"role": "user", "content": "hi"}],
            api_kwargs={},
            active_system_prompt="sys",
            conversation_history=[],
            retry_count=0,
            max_retries=1,
            compression_attempts=0,
            api_call_count=1,
            api_request_id="req",
            api_start_time=time.time(),
            api_duration=0.1,
            effective_task_id="t1",
            turn_id="turn-1",
        )

    assert v.action == "return"
    assert v.retry_count == 1
    assert v.result["failed"] is True


# ---------------------------------------------------------------------------
# 3. ContextVar isolation & subagent cleanup
# ---------------------------------------------------------------------------


def _run_with_profile_context(home: str, secret_key: str, session_id: str, fn):
    home_tok = set_beam_home_override(home)
    secret_tok = set_secret_scope({"API_KEY": secret_key}, profile_home=home)
    try:
        with scoped_current_session_id(session_id):
            return fn()
    finally:
        reset_secret_scope(secret_tok)
        reset_beam_home_override(home_tok)


def test_compression_background_threads_propagate_isolated_contextvars():
    """Concurrent heartbeats and lock refreshers must see their own profile ContextVars."""
    seen_hb: dict[str, tuple] = {}
    seen_refresher: dict[str, tuple] = {}
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def _run_profile(label: str):
        home = f"C:/profiles/{label}"
        secret = f"secret-{label}"
        sid = f"sess-{label}"

        hb_done = threading.Event()
        ref_done = threading.Event()

        def _touch(_desc, **_kwargs):
            with lock:
                seen_hb[label] = (
                    get_beam_home_override(),
                    (current_secret_scope() or {}).get("API_KEY"),
                    get_session_env("BEAM_SESSION_ID"),
                )
            hb_done.set()

        class _DB:
            def refresh_compression_lock(self, *_a, **_k):
                with lock:
                    seen_refresher[label] = (
                        get_beam_home_override(),
                        (current_secret_scope() or {}).get("API_KEY"),
                        get_session_env("BEAM_SESSION_ID"),
                    )
                ref_done.set()
                return False

        def _body():
            barrier.wait(timeout=5)
            agent = SimpleNamespace(_touch_activity=_touch, _last_activity_provenance=None)
            hb = _CompressionActivityHeartbeat(agent, interval_seconds=0.1)
            ref = _CompressionLockLeaseRefresher(
                _DB(), sid, f"holder-{label}", ttl_seconds=1.0, refresh_interval_seconds=0.1
            )
            hb.start()
            ref.start()
            try:
                assert ref_done.wait(timeout=5)
                # Trigger heartbeat tick via _touch_activity
                hb._stop.wait(0.25)
                assert hb_done.wait(timeout=5)
            finally:
                hb.stop()
                ref.stop()

        _run_with_profile_context(home, secret, sid, _body)

    t1 = threading.Thread(target=_run_profile, args=("alpha",))
    t2 = threading.Thread(target=_run_profile, args=("beta",))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert seen_hb == {
        "alpha": ("C:/profiles/alpha", "secret-alpha", "sess-alpha"),
        "beta": ("C:/profiles/beta", "secret-beta", "sess-beta"),
    }
    assert seen_refresher == {
        "alpha": ("C:/profiles/alpha", "secret-alpha", "sess-alpha"),
        "beta": ("C:/profiles/beta", "secret-beta", "sess-beta"),
    }


def test_subagent_lifecycle_launch_cleans_registry_on_submit_error(monkeypatch):
    """If executor.submit raises, launch() must not leak record or correlation_id."""
    parent = SimpleNamespace(session_id="parent-submit-err", enabled_toolsets=["file"])
    child = SimpleNamespace(
        _subagent_id="sa-submit-err",
        _delegate_role="leaf",
        _delegate_depth=1,
        provider="test",
        model="test-model",
    )
    monkeypatch.setattr("tools.delegate_tool._build_child_agent", lambda **_k: child)
    monkeypatch.setattr(
        "agent.subagent_lifecycle._EXECUTOR.submit",
        MagicMock(side_effect=RuntimeError("executor shutdown")),
    )
    service = SubagentLifecycleService(lambda: parent)

    with pytest.raises(RuntimeError, match="executor shutdown"):
        service.launch(SubagentLaunchRequest(goal="fail submit", correlation_id="corr-submit-err"))

    assert "sa-submit-err" not in _REGISTRY.records
    assert ("parent-submit-err", "corr-submit-err") not in _REGISTRY.correlations


def test_subagent_lifecycle_preserves_contextvars_and_clears_agent_on_base_exception(monkeypatch):
    """Concurrent lifecycle launches must keep isolated ContextVars and clear record.agent on BaseException."""
    class _SyntheticBaseError(BaseException):
        pass

    observed: dict[str, tuple] = {}
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def _build_child(**kwargs):
        goal = kwargs["goal"]
        return SimpleNamespace(
            _subagent_id=f"sa-ctx-{goal}",
            _delegate_role="leaf",
            _delegate_depth=1,
            provider="test",
            model="test-model",
        )

    def _run_child(_index, goal, _child, _parent):
        barrier.wait(timeout=5)
        with lock:
            observed[goal] = (
                get_beam_home_override(),
                (current_secret_scope() or {}).get("API_KEY"),
                get_session_env("BEAM_SESSION_ID"),
            )
        if goal == "boom":
            raise _SyntheticBaseError("hard abort")
        return {"status": "completed", "summary": "ok", "api_calls": 1, "duration_seconds": 0.01}

    monkeypatch.setattr("tools.delegate_tool._build_child_agent", _build_child)
    monkeypatch.setattr("tools.delegate_tool._run_single_child", _run_child)

    def _launch_for(label: str):
        parent = SimpleNamespace(session_id=f"parent-{label}", enabled_toolsets=["file"])
        service = SubagentLifecycleService(lambda: parent)

        def _body():
            return service, service.launch(SubagentLaunchRequest(goal=label))

        return _run_with_profile_context(
            f"C:/profiles/{label}", f"tok-{label}", f"sess-{label}", _body
        )

    svc_ok, h_ok = _launch_for("ok")
    svc_boom, h_boom = _launch_for("boom")

    assert svc_ok.wait(h_ok, timeout_seconds=5).state is SubagentState.SUCCEEDED
    with pytest.raises(_SyntheticBaseError, match="hard abort"):
        svc_boom.wait(h_boom, timeout_seconds=5)
    assert svc_boom.status(h_boom).state is SubagentState.FAILED
    assert _REGISTRY.records[h_boom.subagent_id].agent is None
    assert observed == {
        "ok": ("C:/profiles/ok", "tok-ok", "sess-ok"),
        "boom": ("C:/profiles/boom", "tok-boom", "sess-boom"),
    }
    # Cleanup synthetic records so module-level registry stays clean.
    with _REGISTRY.lock:
        _REGISTRY.records.pop(h_ok.subagent_id, None)
        _REGISTRY.records.pop(h_boom.subagent_id, None)
