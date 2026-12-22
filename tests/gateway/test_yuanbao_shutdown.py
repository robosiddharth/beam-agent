"""test_yuanbao_shutdown.py - Yuanbao adapter shutdown teardown timing.

Regression coverage for #40383: a non-responsive Yuanbao WS server must not
stall gateway shutdown. ``websockets`` ``ws.close()`` blocks up to the
connection's ``close_timeout`` (5s) waiting for the server's close-frame echo;
on an idle shutdown the server never replies, so ``_cleanup_ws`` used to wait
the full ~5s. The cleanup path now bounds the close await so a hung server
cannot stall teardown.

These tests assert the *bounding/timing* contract of ``_cleanup_ws`` using
lightweight fakes; force-closing the underlying TCP transport on cancellation
is ``websockets``' responsibility (and harmless at shutdown, where the loop is
tearing down regardless), so it is intentionally out of scope here.
"""

import sys
import os
import asyncio

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import pytest
from gateway.config import PlatformConfig
from gateway.platforms.yuanbao import (
    YuanbaoAdapter,
    ConnectionManager,
    WS_CLOSE_TIMEOUT_S,
)


def make_config(**kwargs):
    extra = kwargs.pop("extra", {})
    extra.setdefault("app_id", "test_key")
    extra.setdefault("app_secret", "test_secret")
    extra.setdefault("ws_url", "wss://test.example.com/ws")
    extra.setdefault("api_domain", "https://test.example.com")
    return PlatformConfig(extra=extra, **kwargs)


class _HangingWS:
    """Fake WS whose close() never gets a server echo — sleeps past the bound."""

    def __init__(self, sleep_s: float):
        self._sleep_s = sleep_s
        self.close_called = False

    async def close(self):
        self.close_called = True
        await asyncio.sleep(self._sleep_s)


class _FastWS:
    """Fake WS whose close() returns promptly (responsive server)."""

    def __init__(self):
        self.close_called = False

    async def close(self):
        self.close_called = True


class _RaisingWS:
    async def close(self):
        raise RuntimeError("connection already reset")


def _connection() -> ConnectionManager:
    return YuanbaoAdapter(make_config())._connection


@pytest.mark.asyncio
async def test_cleanup_ws_does_not_stall_on_hung_server():
    """A server that never echoes the close frame must not stall teardown."""
    cm = _connection()
    hung = _HangingWS(sleep_s=WS_CLOSE_TIMEOUT_S + 4.0)
    cm._ws = hung

    loop = asyncio.get_running_loop()
    start = loop.time()
    await cm._cleanup_ws()
    elapsed = loop.time() - start

    assert hung.close_called
    assert cm._ws is None
    # Bounded by WS_CLOSE_TIMEOUT_S (+ small scheduling slack), not the 5s
    # close_timeout the server would otherwise hold us to.
    assert elapsed < WS_CLOSE_TIMEOUT_S + 1.0




@pytest.mark.asyncio
async def test_cleanup_ws_swallows_close_errors():
    """A close() that raises must still clear the ws reference."""
    cm = _connection()
    cm._ws = _RaisingWS()

    await cm._cleanup_ws()

    assert cm._ws is None


@pytest.mark.asyncio
async def test_concurrent_connect_is_serialized_and_idempotent(monkeypatch):
    """Concurrent open() calls must serialize so only one WS dial runs and no tasks orphan."""
    from unittest.mock import AsyncMock, patch

    adapter = YuanbaoAdapter(make_config())
    cm = adapter._connection
    dial_count = 0
    started_dial = asyncio.Event()
    release_dial = asyncio.Event()

    class _OpenWS:
        open = True

        async def close(self):
            self.open = False

    async def fake_get_token():
        return {"bot_id": "bot-1", "token": "tok-1"}

    async def fake_dial(token_data):
        nonlocal dial_count
        dial_count += 1
        started_dial.set()
        await release_dial.wait()
        cm._ws = _OpenWS()
        cm._connect_id = "cid-1"
        return True

    monkeypatch.setattr(adapter, "_get_cached_token", fake_get_token)
    monkeypatch.setattr(adapter, "_acquire_platform_lock", lambda *a, **kw: True)
    monkeypatch.setattr(adapter, "_release_platform_lock", lambda: None)
    monkeypatch.setattr(cm, "_dial", fake_dial)

    with (
        patch.object(cm, "_heartbeat_loop", new_callable=AsyncMock),
        patch.object(cm, "_receive_loop", new_callable=AsyncMock),
    ):
        t1 = asyncio.create_task(adapter.connect())
        await started_dial.wait()
        t2 = asyncio.create_task(adapter.connect())
        await asyncio.sleep(0)
        release_dial.set()
        results = await asyncio.gather(t1, t2)

        assert results == [True, True]
        assert dial_count == 1
        await adapter.disconnect()
        await adapter.disconnect()  # repeated disconnect is idempotent
        assert cm._reconnect_task is None
        assert cm._heartbeat_task is None
        assert cm._recv_task is None
        assert not adapter._background_tasks
        assert not adapter._inbound_tasks


@pytest.mark.asyncio
async def test_disconnect_cancels_reconnect_and_tracked_background_tasks():
    """disconnect() must cancel and await reconnect, inbound, and background tasks."""
    adapter = YuanbaoAdapter(make_config())
    cm = adapter._connection
    adapter._running = True

    cancelled = []

    async def _hang(label):
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled.append(label)
            raise

    # Schedule a reconnect task and track both background and inbound tasks.
    async def _reconnect_hang():
        await _hang("reconnect")

    cm._reconnect_task = asyncio.create_task(_reconnect_hang())
    adapter._track_task(asyncio.create_task(_hang("bg")))
    from gateway.platforms.yuanbao import DispatchMiddleware
    DispatchMiddleware._track_inbound(adapter, _hang("inbound"), "test-inbound")
    await asyncio.sleep(0)

    await adapter.disconnect()

    assert set(cancelled) == {"reconnect", "bg", "inbound"}
    assert cm._reconnect_task is None
    assert not adapter._background_tasks
    assert not adapter._inbound_tasks


@pytest.mark.asyncio
async def test_open_releases_platform_lock_when_dial_fails(monkeypatch):
    """If _dial() returns False, open() must clean up and release the platform lock."""
    adapter = YuanbaoAdapter(make_config())
    cm = adapter._connection
    released = []

    async def fake_get_token():
        return {"bot_id": "bot-1", "token": "tok-1"}

    async def fake_dial(_token_data):
        return False

    monkeypatch.setattr(adapter, "_get_cached_token", fake_get_token)
    monkeypatch.setattr(adapter, "_acquire_platform_lock", lambda *a, **kw: True)
    monkeypatch.setattr(adapter, "_release_platform_lock", lambda: released.append(True))
    monkeypatch.setattr(cm, "_dial", fake_dial)

    assert await adapter.connect() is False
    assert released == [True]


def test_lifecycle_lock_rebinds_across_event_loops():
    """_get_lifecycle_lock() must return a new lock when called on a different event loop."""
    adapter = YuanbaoAdapter(make_config())
    cm = adapter._connection

    async def _acquire():
        lock = cm._get_lifecycle_lock()
        async with lock:
            return lock

    lock1 = asyncio.run(_acquire())
    lock2 = asyncio.run(_acquire())
    assert lock1 is not lock2
