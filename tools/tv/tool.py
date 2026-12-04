"""BTIE Multi-Brand Smart TV Automation Tool Suite.

Registers TV tools for the Beam AI agent to discover and control smart TVs
(LG webOS, Samsung Tizen, Android TV, Google TV, Roku, Vizio) without arrow navigation.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from tools.registry import registry
from tools.tv.tv_tool import (
    tv_discover,
    tv_input,
    tv_pair,
    tv_play,
    tv_power,
    tv_search,
    tv_status,
    tv_volume,
)

__all__ = [
    "tv_discover",
    "tv_input",
    "tv_pair",
    "tv_play",
    "tv_power",
    "tv_search",
    "tv_status",
    "tv_volume",
]


TV_POWER_SCHEMA = {
    "name": "tv_power",
    "description": "Turn the TV on or off. State can be 'on' (wakes via Wake-on-LAN) or 'off' (powers down).",
    "parameters": {
        "type": "object",
        "properties": {
            "state": {
                "type": "string",
                "enum": ["on", "off"],
                "description": "Desired power state ('on' or 'off')",
            },
            "tv": {
                "type": "string",
                "description": "Optional TV name, IP, or room if multiple TVs are paired",
            },
        },
        "required": ["state"],
    },
}

TV_PLAY_SCHEMA = {
    "name": "tv_play",
    "description": "Open and play a show, movie, video, music, or app on the TV via direct deep link.",
    "parameters": {
        "type": "object",
        "properties": {
            "title_or_link": {
                "type": "string",
                "description": "What to watch/play (e.g. 'Stranger Things', 'Dune 2', 'lofi beats', or URL)",
            },
            "app": {
                "type": "string",
                "description": "Optional platform name ('netflix', 'youtube', 'spotify', 'prime', 'disney', 'max')",
            },
            "tv": {
                "type": "string",
                "description": "Optional TV name or room",
            },
        },
        "required": ["title_or_link"],
    },
}

TV_SEARCH_SCHEMA = {
    "name": "tv_search",
    "description": "Search for content inside an app on the TV directly without on-screen keyboard typing.",
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "What to search for",
            },
            "app": {
                "type": "string",
                "description": "Optional target app (default: 'youtube')",
            },
            "tv": {
                "type": "string",
                "description": "Optional TV name or room",
            },
        },
        "required": ["query"],
    },
}

TV_VOLUME_SCHEMA = {
    "name": "tv_volume",
    "description": "Control TV audio volume and muting.",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["up", "down", "mute", "unmute", "get"],
                "description": "Volume action ('up', 'down', 'mute', 'unmute', or 'get')",
            },
            "level": {
                "type": "integer",
                "minimum": 0,
                "maximum": 100,
                "description": "Exact volume level percentage (0 to 100)",
            },
            "tv": {
                "type": "string",
                "description": "Optional TV name or room",
            },
        },
    },
}

TV_INPUT_SCHEMA = {
    "name": "tv_input",
    "description": "Switch video input on the TV.",
    "parameters": {
        "type": "object",
        "properties": {
            "source": {
                "type": "string",
                "description": "Input to switch to (e.g. 'HDMI 1', 'HDMI 2', 'PlayStation', 'Xbox')",
            },
            "tv": {
                "type": "string",
                "description": "Optional TV name or room",
            },
        },
        "required": ["source"],
    },
}

TV_STATUS_SCHEMA = {
    "name": "tv_status",
    "description": "Query current TV status including power state, active foreground app, and volume level.",
    "parameters": {
        "type": "object",
        "properties": {
            "tv": {
                "type": "string",
                "description": "Optional TV name or room",
            },
        },
    },
}

TV_DISCOVER_SCHEMA = {
    "name": "tv_discover",
    "description": "Scan the local Wi-Fi / Ethernet subnet to discover all smart TVs.",
    "parameters": {
        "type": "object",
        "properties": {
            "timeout": {
                "type": "integer",
                "description": "Scan duration in seconds (default: 4)",
            },
        },
    },
}

TV_PAIR_SCHEMA = {
    "name": "tv_pair",
    "description": "Pair a smart TV with Beam so it can be controlled silently in the future.",
    "parameters": {
        "type": "object",
        "properties": {
            "device": {
                "type": "string",
                "description": "TV IP address or discovered device ID",
            },
            "pin": {
                "type": "string",
                "description": "Optional PIN displayed on TV (for Android TV or Vizio)",
            },
            "brand": {
                "type": "string",
                "description": "TV brand ('lg_webos', 'samsung_tizen', 'android_tv', 'roku', 'vizio')",
            },
            "name": {
                "type": "string",
                "description": "Friendly name (e.g. 'Living Room LG OLED')",
            },
            "room": {
                "type": "string",
                "description": "Room name (default: 'living_room')",
            },
        },
        "required": ["device"],
    },
}


def _handle_tv_power(args: dict, **kwargs) -> str:
    res = tv_power(state=args.get("state", "on"), tv=args.get("tv"))
    return json.dumps(res, ensure_ascii=False)


def _handle_tv_play(args: dict, **kwargs) -> str:
    res = tv_play(title_or_link=args.get("title_or_link", ""), app=args.get("app"), tv=args.get("tv"))
    return json.dumps(res, ensure_ascii=False)


def _handle_tv_search(args: dict, **kwargs) -> str:
    res = tv_search(query=args.get("query", ""), app=args.get("app"), tv=args.get("tv"))
    return json.dumps(res, ensure_ascii=False)


def _handle_tv_volume(args: dict, **kwargs) -> str:
    res = tv_volume(action=args.get("action"), level=args.get("level"), tv=args.get("tv"))
    return json.dumps(res, ensure_ascii=False)


def _handle_tv_input(args: dict, **kwargs) -> str:
    res = tv_input(source=args.get("source", ""), tv=args.get("tv"))
    return json.dumps(res, ensure_ascii=False)


def _handle_tv_status(args: dict, **kwargs) -> str:
    res = tv_status(tv=args.get("tv"))
    return json.dumps(res, ensure_ascii=False)


def _handle_tv_discover(args: dict, **kwargs) -> str:
    res = tv_discover(timeout=args.get("timeout", 4))
    return json.dumps(res, ensure_ascii=False)


def _handle_tv_pair(args: dict, **kwargs) -> str:
    res = tv_pair(
        device=args.get("device", ""),
        pin=args.get("pin"),
        brand=args.get("brand"),
        name=args.get("name"),
        room=args.get("room", "living_room"),
    )
    return json.dumps(res, ensure_ascii=False)


registry.register(
    name="tv_power",
    toolset="tv",
    schema=TV_POWER_SCHEMA,
    handler=_handle_tv_power,
    emoji="📺",
)

registry.register(
    name="tv_play",
    toolset="tv",
    schema=TV_PLAY_SCHEMA,
    handler=_handle_tv_play,
    emoji="📺",
)

registry.register(
    name="tv_search",
    toolset="tv",
    schema=TV_SEARCH_SCHEMA,
    handler=_handle_tv_search,
    emoji="📺",
)

registry.register(
    name="tv_volume",
    toolset="tv",
    schema=TV_VOLUME_SCHEMA,
    handler=_handle_tv_volume,
    emoji="📺",
)

registry.register(
    name="tv_input",
    toolset="tv",
    schema=TV_INPUT_SCHEMA,
    handler=_handle_tv_input,
    emoji="📺",
)

registry.register(
    name="tv_status",
    toolset="tv",
    schema=TV_STATUS_SCHEMA,
    handler=_handle_tv_status,
    emoji="📺",
)

registry.register(
    name="tv_discover",
    toolset="tv",
    schema=TV_DISCOVER_SCHEMA,
    handler=_handle_tv_discover,
    emoji="📺",
)

registry.register(
    name="tv_pair",
    toolset="tv",
    schema=TV_PAIR_SCHEMA,
    handler=_handle_tv_pair,
    emoji="📺",
)
