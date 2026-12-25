"""BTIE High-Level Intent Tools for the AI Agent."""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextvars
from typing import Any, Coroutine, Dict, Optional

from tools.tv.engine import TVAutomationEngine, get_tv_engine


def _run_sync(coro: Coroutine) -> Any:
    """Safely runs an async coroutine from synchronous tool entrypoints."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(contextvars.copy_context().run, asyncio.run, coro).result()
    return asyncio.run(coro)



def tv_power(state: str, tv: Optional[str] = None) -> dict[str, Any]:
    """Turn the TV on or off.

    Args:
        state: "on" (wakes via Wake-on-LAN) or "off" (powers down).
        tv: Optional TV name or room (e.g. "living room tv", "bedroom"). If omitted, uses the active TV.
    """
    engine = get_tv_engine()
    res = _run_sync(engine.power(state=state, device_query=tv))
    return res.to_dict()


def tv_play(title_or_link: str, app: Optional[str] = None, tv: Optional[str] = None) -> dict[str, Any]:
    """Open and play a show, movie, video, music, or app on the TV via direct deep link.

    Args:
        title_or_link: What to watch/play (e.g. "Stranger Things", "Dune 2", "lofi hip hop beats", or direct URL).
        app: Optional platform name (e.g. "netflix", "youtube", "spotify", "prime", "disney", "max").
        tv: Optional TV name or room. If omitted, uses the active TV.
    """
    engine = get_tv_engine()
    res = _run_sync(engine.play(title_or_link=title_or_link, platform_hint=app, device_query=tv))
    return res.to_dict()


def tv_search(query: str, app: Optional[str] = None, tv: Optional[str] = None) -> dict[str, Any]:
    """Search for content inside an app on the TV directly without on-screen keyboard typing.

    Args:
        query: What to search for (e.g. "cooking recipes", "sci-fi movies 2026").
        app: Optional target app (e.g. "youtube", "netflix", "spotify"). Defaults to youtube.
        tv: Optional TV name or room.
    """
    engine = get_tv_engine()
    res = _run_sync(engine.search(query=query, app_hint=app, device_query=tv))
    return res.to_dict()


def tv_volume(
    action: Optional[str] = None,
    level: Optional[int] = None,
    tv: Optional[str] = None,
) -> dict[str, Any]:
    """Control TV audio volume and muting.

    Args:
        action: "up" (step up +5), "down" (step down -5), "mute", "unmute", or "get".
        level: Exact volume level from 0 to 100 (e.g. 20, 50).
        tv: Optional TV name or room.
    """
    engine = get_tv_engine()
    act = (action or "").strip().lower()

    mute: Optional[bool] = None
    step: Optional[int] = None

    if act == "mute":
        mute = True
    elif act == "unmute":
        mute = False
    elif act == "up":
        step = 5
    elif act == "down":
        step = -5

    res = _run_sync(engine.volume(level=level, mute=mute, step=step, device_query=tv))
    return res.to_dict()


def tv_input(source: str, tv: Optional[str] = None) -> dict[str, Any]:
    """Switch video input on the TV.

    Args:
        source: Input to switch to (e.g. "HDMI 1", "HDMI 2", "PlayStation", "Xbox").
        tv: Optional TV name or room.
    """
    engine = get_tv_engine()
    res = _run_sync(engine.set_input(input_source=source, device_query=tv))
    return res.to_dict()


def tv_status(tv: Optional[str] = None) -> dict[str, Any]:
    """Check the TV's status including power state, active foreground app, and volume level.

    Args:
        tv: Optional TV name or room.
    """
    engine = get_tv_engine()
    res = _run_sync(engine.status(device_query=tv))
    return res.to_dict()


def tv_discover(timeout: int = 4) -> dict[str, Any]:
    """Scan the local Wi-Fi / Ethernet subnet to discover all smart TVs.

    Args:
        timeout: Scan duration in seconds (default: 4).
    """
    engine = get_tv_engine()
    tvs = engine.discover_tvs(timeout=float(timeout))
    return {
        "count": len(tvs),
        "devices": [dev.to_dict() for dev in tvs],
    }


def tv_pair(
    device: str,
    pin: Optional[str] = None,
    brand: Optional[str] = None,
    name: Optional[str] = None,
    room: str = "living_room",
) -> dict[str, Any]:
    """Pair a TV with Beam so it can be controlled silently in the future.

    Args:
        device: TV IP address or device ID.
        pin: Optional PIN displayed on TV (for Android TV or Vizio).
        brand: TV brand ("lg_webos", "samsung_tizen", "android_tv", "roku", "vizio").
        name: Friendly name (e.g. "Living Room LG TV").
        room: Room name (default: "living_room").
    """
    engine = get_tv_engine()
    res = _run_sync(engine.pair_tv(
        device_id_or_ip=device,
        brand=brand,
        pin=pin,
        name=name,
        room=room,
    ))
    return res.to_dict()
