"""Regression tests for provider streaming integrity across Gemini, Bedrock, Anthropic,
and shared stream accumulators."""

from __future__ import annotations

import contextlib
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from agent.anthropic_adapter import _stream_final_message
from agent.auxiliary_client import (
    _ChatStreamAccumulator,
    _aggregate_chat_stream,
    _anthropic_aux_stream_event_hook,
    aux_progress_hook,
)
from agent.auxiliary_stream_watchdog import _close_chunk_stream
from agent.bedrock_adapter import stream_converse_with_callbacks
from agent.chat_completion_helpers_tool_calls import _ToolCallAccumulator
from agent.conversation_compression import CompressionCommitFence
from agent.errors import EmptyStreamError
from agent.gemini_native_adapter import (
    AsyncGeminiNativeClient,
    GeminiAPIError,
    translate_stream_event,
)
from agent.relay_llm import AnthropicStreamAccumulator


def _chunk(
    *,
    content=None,
    reasoning=None,
    tool_calls=None,
    finish_reason=None,
):
    delta = SimpleNamespace(
        content=content,
        reasoning=reasoning,
        reasoning_content=None,
        reasoning_details=None,
        tool_calls=tool_calls,
    )
    return SimpleNamespace(
        id="c1",
        model="m1",
        choices=[SimpleNamespace(delta=delta, finish_reason=finish_reason)],
        usage=None,
    )


def _anthropic_stream_cm(final_message, events):
    stream = MagicMock()
    stream.__iter__ = MagicMock(return_value=iter(events))
    stream.get_final_message = MagicMock(return_value=final_message)
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=stream)
    cm.__exit__ = MagicMock(return_value=False)
    return cm, stream


class _ClosableStream:
    def __init__(self, items, *, fail_after=None):
        self._items = list(items)
        self._fail_after = fail_after
        self.closed = False

    def __iter__(self):
        for idx, item in enumerate(self._items):
            if self._fail_after is not None and idx == self._fail_after:
                raise RuntimeError("boom mid-stream")
            yield item

    def close(self):
        self.closed = True


# ---------------------------------------------------------------------------
# Interleaved / parallel tool-call slots & argument isolation
# ---------------------------------------------------------------------------


def test_bedrock_interleaved_tool_and_text_blocks_stay_isolated_and_ordered():
    events = [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockStart": {"contentBlockIndex": 0, "start": {"toolUse": {"toolUseId": "t1", "name": "first"}}}},
        {"contentBlockStart": {"contentBlockIndex": 1, "start": {"toolUse": {"toolUseId": "t2", "name": "second"}}}},
        {"contentBlockDelta": {"contentBlockIndex": 2, "delta": {"text": "note "}}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"toolUse": {"input": '{"a":'}}}},
        {"contentBlockDelta": {"contentBlockIndex": 1, "delta": {"toolUse": {"input": '{"b": 2}'}}}},
        {"contentBlockDelta": {"contentBlockIndex": 2, "delta": {"text": "ok"}}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"toolUse": {"input": " 1}"}}}},
        # Out-of-order block stops: block 1 closes before block 0.
        {"contentBlockStop": {"contentBlockIndex": 1}},
        {"contentBlockStop": {"contentBlockIndex": 0}},
        {"contentBlockStop": {"contentBlockIndex": 2}},
        {"messageStop": {"stopReason": "tool_use"}},
    ]

    result = stream_converse_with_callbacks({"stream": events})
    msg = result.choices[0].message

    assert msg.content == "note ok"
    assert [(tc.id, tc.function.name, json.loads(tc.function.arguments)) for tc in msg.tool_calls] == [
        ("t1", "first", {"a": 1}),
        ("t2", "second", {"b": 2}),
    ]


def test_bedrock_missing_and_duplicate_tool_ids_are_made_unique():
    events = [
        {"contentBlockStart": {"contentBlockIndex": 0, "start": {"toolUse": {"name": "a"}}}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"toolUse": {"input": "{}"}}}},
        {"contentBlockStop": {"contentBlockIndex": 0}},
        {"contentBlockStart": {"contentBlockIndex": 1, "start": {"toolUse": {"toolUseId": "dup", "name": "b"}}}},
        {"contentBlockDelta": {"contentBlockIndex": 1, "delta": {"toolUse": {"input": "{}"}}}},
        {"contentBlockStop": {"contentBlockIndex": 1}},
        {"contentBlockStart": {"contentBlockIndex": 2, "start": {"toolUse": {"toolUseId": "dup", "name": "c"}}}},
        {"contentBlockDelta": {"contentBlockIndex": 2, "delta": {"toolUse": {"input": "{}"}}}},
        {"contentBlockStop": {"contentBlockIndex": 2}},
        {"messageStop": {"stopReason": "tool_use"}},
    ]

    result = stream_converse_with_callbacks({"stream": events})
    ids = [tc.id for tc in result.choices[0].message.tool_calls]
    assert all(ids)
    assert len(set(ids)) == 3


def test_gemini_non_prefix_args_update_same_call_id_does_not_corrupt_json():
    slots = {}
    first = translate_stream_event(
        {"candidates": [{"content": {"parts": [{"functionCall": {"id": "c1", "name": "lookup", "args": {"a": 1}}}]}}]},
        model="gemini-3-pro",
        tool_call_indices=slots,
    )
    second = translate_stream_event(
        {"candidates": [{"content": {"parts": [{"functionCall": {"id": "c1", "name": "lookup", "args": {"a": 1, "b": 2}}}]}}]},
        model="gemini-3-pro",
        tool_call_indices=slots,
    )

    acc = _ToolCallAccumulator()
    for chunk in first + second:
        for tc in chunk.choices[0].delta.tool_calls or []:
            acc.feed(tc)
    assembled = acc.materialize()
    assert len(assembled) == 1
    assert assembled[0]["id"] == "c1"
    assert json.loads(assembled[0]["function"]["arguments"]) == {"a": 1}


def test_anthropic_accumulator_isolates_parallel_blocks_and_rejects_bool_index():
    acc = AnthropicStreamAccumulator()
    acc.observe({"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "t1", "name": "one"}})
    acc.observe({"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "t2", "name": "two"}})
    acc.observe({"type": "content_block_delta", "index": True, "delta": {"type": "input_json_delta", "partial_json": "IGNORED"}})
    acc.observe({"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": '{"x":'}})
    acc.observe({"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": '{"y": 2}'}})
    acc.observe({"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": " 1}"}})

    blocks = acc.finalize()["content"]
    assert [(b["id"], b["name"], b["input"]) for b in blocks] == [
        ("t1", "one", {"x": 1}),
        ("t2", "two", {"y": 2}),
    ]


def test_chat_accumulators_handle_interleaved_reused_index_and_int_ids():
    deltas = [
        SimpleNamespace(index=0, id=0, function=SimpleNamespace(name="first", arguments='{"a":')),
        SimpleNamespace(index=0, id=1, function=SimpleNamespace(name="second", arguments='{"b": 2}')),
        SimpleNamespace(index=0, id=0, function=SimpleNamespace(name=None, arguments=" 1}")),
    ]

    tc_acc = _ToolCallAccumulator()
    for d in deltas:
        tc_acc.feed(d)
    materialized = tc_acc.materialize()
    assert [(materialized[k]["id"], materialized[k]["function"]["name"], json.loads(materialized[k]["function"]["arguments"]))
            for k in sorted(materialized)] == [
        ("0", "first", {"a": 1}),
        ("1", "second", {"b": 2}),
    ]

    aux_acc = _ChatStreamAccumulator()
    for d in deltas:
        aux_acc.feed(_chunk(tool_calls=[d]))
    aux_acc.feed(_chunk(finish_reason="tool_calls"))
    tool_calls = aux_acc.finish().choices[0].message.tool_calls
    assert [(tc.id, tc.function.name, json.loads(tc.function.arguments)) for tc in tool_calls] == [
        ("0", "first", {"a": 1}),
        ("1", "second", {"b": 2}),
    ]


# ---------------------------------------------------------------------------
# Malformed / truncated streams & stream handle cleanup
# ---------------------------------------------------------------------------


def test_bedrock_invalid_tool_json_raises_and_closes_stream():
    stream = _ClosableStream([
        {"contentBlockStart": {"contentBlockIndex": 0, "start": {"toolUse": {"toolUseId": "t1", "name": "write"}}}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"toolUse": {"input": '{"path": "/tmp/'}}}},
        {"contentBlockStop": {"contentBlockIndex": 0}},
        {"messageStop": {"stopReason": "tool_use"}},
    ])
    with pytest.raises(EmptyStreamError, match="invalid JSON"):
        stream_converse_with_callbacks({"stream": stream})
    assert stream.closed is True


def test_bedrock_unclosed_tool_and_malformed_events_handled_and_closed():
    malformed = _ClosableStream([
        None,
        "not-a-dict",
        {"contentBlockStart": "bad"},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": 123}}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": "ok"}}},
        {"contentBlockStop": {"contentBlockIndex": 0}},
        {"metadata": {"usage": "bad"}},
        {"messageStop": {"stopReason": "end_turn"}},
    ])
    res = stream_converse_with_callbacks({"stream": malformed})
    assert res.choices[0].message.content == "ok"
    assert malformed.closed is True

    unclosed = _ClosableStream([
        {"contentBlockStart": {"contentBlockIndex": 0, "start": {"toolUse": {"toolUseId": "t1", "name": "write"}}}},
        {"messageStop": {"stopReason": "tool_use"}},
    ])
    with pytest.raises(EmptyStreamError, match="incomplete toolUse"):
        stream_converse_with_callbacks({"stream": unclosed})
    assert unclosed.closed is True


def test_bedrock_in_stream_error_raises_and_closes_stream():
    stream = _ClosableStream([
        {"internalServerException": {"message": "upstream blew up"}},
    ])
    with pytest.raises(RuntimeError, match="upstream blew up"):
        stream_converse_with_callbacks({"stream": stream})
    assert stream.closed is True


def test_gemini_malformed_events_and_in_stream_error():
    assert translate_stream_event(None, model="gemini-3-pro", tool_call_indices={}) == []
    assert translate_stream_event({"candidates": "bad"}, model="gemini-3-pro", tool_call_indices={}) == []
    assert translate_stream_event(
        {"candidates": [{"content": "bad", "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": "bad"}},
        model="gemini-3-pro",
        tool_call_indices={},
    )[0].usage.prompt_tokens == 0

    with pytest.raises(GeminiAPIError, match="overloaded"):
        translate_stream_event(
            {"error": {"code": 503, "status": "UNAVAILABLE", "message": "overloaded"}},
            model="gemini-3-pro",
            tool_call_indices={},
        )


@pytest.mark.asyncio
async def test_gemini_async_stream_closes_iterator_on_early_break():
    closed = []

    def _gen():
        try:
            yield SimpleNamespace(id="1")
            yield SimpleNamespace(id="2")
        finally:
            closed.append(True)

    it = _gen()
    sentinel = object()
    sync_client = SimpleNamespace(
        api_key="k",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **_kw: it)),
        _advance_stream_iterator=lambda iterator: (
            (True, None) if (item := next(iterator, sentinel)) is sentinel else (False, item)
        ),
        close=lambda: None,
    )
    client = AsyncGeminiNativeClient(sync_client)
    async with contextlib.aclosing(await client.chat.completions.create(stream=True)) as stream:
        async for _item in stream:
            break
    assert closed == [True]


def test_anthropic_stream_final_message_rejects_in_stream_error_and_incomplete_tool_use():
    err_event = SimpleNamespace(type="error", error=SimpleNamespace(message="overloaded"))
    cm, _stream = _anthropic_stream_cm(
        SimpleNamespace(content=[], stop_reason=None),
        [err_event],
    )
    with pytest.raises(RuntimeError, match="overloaded"):
        _stream_final_message(lambda **_kw: cm, {"model": "claude-test"}, "", None, None)
    assert cm.__exit__.called

    partial_tool = SimpleNamespace(
        content=[SimpleNamespace(type="tool_use", id="t1", name="write", input={})],
        stop_reason=None,
    )
    cm2, _stream2 = _anthropic_stream_cm(partial_tool, [SimpleNamespace(type="message_stop")])
    with pytest.raises(EmptyStreamError, match="tool_use"):
        _stream_final_message(lambda **_kw: cm2, {"model": "claude-test"}, "", None, None)
    assert cm2.__exit__.called


def test_anthropic_accumulator_marks_invalid_partial_json_instead_of_stringifying():
    from agent.chat_completion_helpers import _StreamingCall
    from agent.transports.anthropic import AnthropicTransport

    acc = AnthropicStreamAccumulator()
    acc.observe({"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "t1", "name": "run"}})
    acc.observe({"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": '{"cmd": "ls'}})
    acc.observe({"type": "message_delta", "delta": {"stop_reason": "tool_use"}})

    block = acc.finalize()["content"][0]
    assert block["input"] == {}
    assert block["_invalid_input_json"] is True

    response = acc.response()
    with pytest.raises(EmptyStreamError, match="invalid JSON"):
        _StreamingCall._check_anthropic_message(response)
    with pytest.raises(EmptyStreamError, match="invalid JSON"):
        AnthropicTransport().normalize_response(response)


def test_aux_chat_stream_truncation_raises_and_closes_and_handles_malformed_chunks():
    stream = _ClosableStream([
        None,
        SimpleNamespace(id="c1", model="m1", choices="bad", usage=None),
        _chunk(tool_calls=[SimpleNamespace(index=0, id="call_1", function=SimpleNamespace(name="run", arguments='{"a":'))]),
    ])
    with pytest.raises(EmptyStreamError, match="truncated tool-call arguments"):
        _aggregate_chat_stream(stream)
    assert stream.closed is True

    # Non-callable close must fall back to callable aclose.
    called = []
    obj = SimpleNamespace(close="not-callable", aclose=lambda: called.append(True))
    _close_chunk_stream(obj, allow_aclose=True)
    assert called == [True]


# ---------------------------------------------------------------------------
# Non-content keepalive frames must not falsely refresh progress
# ---------------------------------------------------------------------------


def test_keepalive_frames_do_not_advance_progress_for_anthropic_or_chat(monkeypatch):
    now = [10.0]
    monkeypatch.setattr("agent.conversation_compression.time.monotonic", lambda: now[0])
    fence = CompressionCommitFence()
    now[0] = 25.0

    # Anthropic aux hook: ping + empty deltas must not touch fence.
    hook = _anthropic_aux_stream_event_hook()
    with aux_progress_hook(fence.touch_progress):
        hook(SimpleNamespace(type="ping"))
        hook(SimpleNamespace(type="message_start"))
        hook(SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text="")))
        hook(SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="input_json_delta", partial_json="")))
        assert fence.seconds_since_progress() >= 15.0

        hook(SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text="hi")))
        assert fence.seconds_since_progress() < 0.05

    # Chat accumulator: keepalives / None / malformed choices must not touch fence.
    now[0] = 40.0
    acc = _ChatStreamAccumulator()
    with aux_progress_hook(fence.touch_progress):
        acc.feed(None)
        acc.feed(SimpleNamespace(id=None, model=None, choices=[], usage=None))
        acc.feed(SimpleNamespace(id=None, model=None, choices="bad", usage=None))
        acc.feed(_chunk(content="", reasoning=""))
        assert fence.seconds_since_progress() >= 15.0

        acc.feed(_chunk(content="real"))
        assert fence.seconds_since_progress() < 0.05
