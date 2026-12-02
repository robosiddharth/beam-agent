"""Chat-tab WebSocket routes: the retired /api/pty, the /api/ws gateway
sidecar and /api/pub + /api/events broadcast.

Helpers/state that tests monkeypatch on ``web_server`` stay there and are
reached through the late-binding seam (cycle-safe).
"""

import asyncio
import logging
import re
from typing import Any, Optional

from fastapi import APIRouter, FastAPI, WebSocket, WebSocketDisconnect

from beam_cli.web_deps import LateState, late
from beam_cli.web_server_chat import _ws_auth_ok, _ws_request_is_allowed

_log = logging.getLogger("beam_cli.web_server")
router = APIRouter()

# Late-bound so a test's monkeypatch on the owning module wins at call time.
_ws_auth_reason = late("_ws_auth_reason", "beam_cli.web_server_chat")
_ws_client_reason = late("_ws_client_reason", "beam_cli.web_server_chat")
_ws_host_origin_reason = late("_ws_host_origin_reason", "beam_cli.web_server_chat")
_DASHBOARD_EMBEDDED_CHAT_ENABLED = LateState("_DASHBOARD_EMBEDDED_CHAT_ENABLED")


def _get_event_state(app: FastAPI):
    """(event_channels, event_lock) from app.state, lazily initialised when the
    lifespan hasn't run (TestClient without a ``with`` block). The lifespan path
    is preferred because it creates the Lock on the correct event loop."""
    try:
        return app.state.event_channels, app.state.event_lock
    except AttributeError:
        app.state.event_channels = {}
        app.state.event_lock = asyncio.Lock()
        return app.state.event_channels, app.state.event_lock


_VALID_CHANNEL_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _ws_auth_mode() -> str:
    """Short label for the active WS auth mode — logged on every connection."""
    from beam_cli.web_server_chat import _LOOPBACK_HOSTS
    from beam_cli.web_server import app
    if getattr(app.state, "auth_required", False):
        return "gated"
    bound_host = (getattr(app.state, "bound_host", "") or "").strip().lower()
    if bound_host and bound_host not in _LOOPBACK_HOSTS:
        return "insecure"
    return "loopback"


async def _broadcast_event(app: Any, channel: str, payload: str) -> None:
    """Fan out one publisher frame to every subscriber on `channel`."""
    event_channels, event_lock = _get_event_state(app)
    async with event_lock:
        subs = list(event_channels.get(channel, ()))
    for sub in subs:
        try:
            await sub.send_text(payload)
        except Exception:
            # Subscriber went away mid-send; /api/events' finally removes it.
            _log.warning("broadcast send failed for subscriber on %s", channel, exc_info=True)


def _channel_or_close_code(ws: WebSocket) -> Optional[str]:
    """Channel id from the query string, or None if invalid."""
    channel = ws.query_params.get("channel", "")
    return channel if _VALID_CHANNEL_RE.match(channel) else None


def _ws_close_reason(text: str) -> str:
    """Clamp to RFC 6455's 123-byte close-reason limit (uvicorn raises past it);
    reasons embed an attacker-controlled origin, so truncate rather than crash."""
    encoded = text.encode("utf-8", "replace")
    if len(encoded) <= 123:
        return text
    return encoded[:120].decode("utf-8", "ignore") + "..."


async def _ws_gate(ws: WebSocket, kind: str) -> Optional[tuple[str, str, str]]:
    """Run the pre-accept gates for /api/pty.

    Each gate maps to a distinct close code so the log and the browser banner
    agree on the cause: 4404 chat disabled, 4401 bad credential, 4403
    host/origin mismatch, 4408 peer not allowed. Returns ``(peer, mode, cred)``
    once every gate passes, or None after closing the socket.
    """
    peer = ws.client.host if ws.client else "?"
    if not _DASHBOARD_EMBEDDED_CHAT_ENABLED:
        _log.info("%s refused: embedded chat disabled peer=%s", kind, peer)
        await ws.close(code=4404, reason="embedded chat disabled")
        return None

    auth_reason, cred = _ws_auth_reason(ws)
    mode = _ws_auth_mode()
    if auth_reason is not None:
        _log.warning("%s auth rejected reason=%s mode=%s cred=%s peer=%s", kind, auth_reason, mode, cred, peer)
        await ws.close(code=4401, reason=_ws_close_reason(f"auth: {auth_reason}"))
        return None

    host_origin_reason = _ws_host_origin_reason(ws)
    if host_origin_reason is not None:
        _log.warning("%s refused: %s peer=%s", kind, host_origin_reason, peer)
        await ws.close(code=4403, reason=_ws_close_reason(host_origin_reason))
        return None

    client_reason = _ws_client_reason(ws)
    if client_reason is not None:
        _log.warning("%s refused: %s", kind, client_reason)
        await ws.close(code=4408, reason=_ws_close_reason(client_reason))
        return None
    return peer, mode, cred


async def _close_unless_sidecar_allowed(ws: WebSocket) -> bool:
    """Pre-accept gates for the /api/ws, /api/pub and /api/events sidecars:
    4403 when chat is disabled or the request isn't allowed, 4401 on bad auth."""
    if not _DASHBOARD_EMBEDDED_CHAT_ENABLED:
        await ws.close(code=4403)
        return False
    if not _ws_auth_ok(ws):
        await ws.close(code=4401)
        return False
    if not _ws_request_is_allowed(ws):
        await ws.close(code=4403)
        return False
    return True


@router.websocket("/api/pty")
async def pty_ws(ws: WebSocket) -> None:
    """Retired: the dashboard's Chat tab no longer embeds a terminal.

    It used to spawn the Ink TUI over a POSIX PTY. That UI no longer ships, so
    the only truthful response is a deterministic one: say where chat went and
    close. Closing (instead of 404) keeps an already-loaded SPA from retrying
    the upgrade in a loop. The auth gates still run first — an unauthenticated
    peer must not learn anything from this endpoint.
    """
    gate = await _ws_gate(ws, "pty")
    if gate is None:
        return
    peer, mode, cred = gate
    await ws.accept()
    _log.info("pty refused as retired peer=%s mode=%s cred=%s", peer, mode, cred)
    await ws.send_text(
        "\r\n\x1b[33mEmbedded chat is no longer available in the dashboard.\x1b[0m\r\n"
        "\x1b[2mUse the Beam Desktop app, or run `beam chat` in a terminal.\x1b[0m\r\n"
    )
    await ws.close(code=1011)


# --- /api/ws: JSON-RPC sidecar for the Chat tab. Drives the same
# tui_gateway.dispatch surface the Desktop uses over stdio so the dashboard can
# render structured metadata next to the transcript; both transports bind to
# the same session id, so agent emits fan out to both sinks.


@router.websocket("/api/ws")
async def gateway_ws(ws: WebSocket) -> None:
    if not await _close_unless_sidecar_allowed(ws):
        return
    from beam_cli.mcp_startup import start_deferred_mcp_discovery_now
    from tui_gateway.ws import handle_ws

    # First chat client of a standalone dashboard: fire the discovery armed at boot (no-op
    # otherwise). Off-loop: the first act is a config read + the ~350 ms `mcp` SDK import.
    await asyncio.to_thread(start_deferred_mcp_discovery_now)

    # The authenticated identity (ticket / internal credential) stamped by
    # _ws_auth_reason becomes the identity authority for privileged RPCs
    # (browser.controller.register). None on the legacy token path.
    await handle_ws(
        ws,
        auth_identity=getattr(ws, "_beam_auth_identity", None),
        subprotocol=getattr(ws, "_beam_ws_subprotocol", None),
    )


# --- /api/pub + /api/events: a publisher opens /api/pub (BEAM_TUI_SIDECAR_URL)
# and writes every dispatcher emit through it; the dashboard fans frames out to
# /api/events subscribers on the same channel — the React sidebar's tool-call
# feed without touching the child's stdio handshake.


async def _accept_channel_ws(ws: WebSocket) -> Optional[str]:
    if not await _close_unless_sidecar_allowed(ws):
        return None
    channel = _channel_or_close_code(ws)
    if not channel:
        await ws.close(code=4400)
        return None
    await ws.accept()
    return channel


@router.websocket("/api/pub")
async def pub_ws(ws: WebSocket) -> None:
    channel = await _accept_channel_ws(ws)
    if channel is None:
        return
    try:
        while True:
            await _broadcast_event(ws.app, channel, await ws.receive_text())
    except WebSocketDisconnect:
        pass


@router.websocket("/api/events")
async def events_ws(ws: WebSocket) -> None:
    channel = await _accept_channel_ws(ws)
    if channel is None:
        return
    event_channels, event_lock = _get_event_state(ws.app)
    async with event_lock:
        event_channels.setdefault(channel, set()).add(ws)
    try:
        while True:
            # Subscribers don't speak — receive() just blocks until disconnect.
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        async with event_lock:
            subs = event_channels.get(channel)
            if subs is not None:
                subs.discard(ws)
                if not subs:
                    event_channels.pop(channel, None)
