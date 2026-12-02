"""BTIE Guided TV Onboarding and Tool Filtering for AI Agent Context."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional

from tools.tv.catalog.models import lookup_tv_by_model_or_brand
from tools.tv.engine import TVAutomationEngine, get_tv_engine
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
from tools.tv.types import TVBrand, TVDevice

logger = logging.getLogger(__name__)


def ask_user_tv_brand_cli(input_func: Callable[[str], str] = input) -> Optional[TVBrand]:
    """Interactive console prompt asking the user which TV brand they have."""
    print("\n" + "=" * 50)
    print("📺 Welcome to Beam Smart TV Setup!")
    print("Which TV brand do you have in your home?")
    print("=" * 50)
    print("1. LG Smart TV (webOS)")
    print("2. Samsung Smart TV (Tizen)")
    print("3. Android TV / Google TV (Sony, TCL, Hisense, Shield, Chromecast)")
    print("4. Roku TV / Streaming Stick")
    print("5. Vizio SmartCast")
    print("6. Auto-Scan Local Wi-Fi Network")
    print("=" * 50)

    try:
        choice = input_func("Enter choice [1-6]: ").strip()
    except (EOFError, KeyboardInterrupt):
        return None

    brand_map = {
        "1": TVBrand.LG_WEBOS,
        "2": TVBrand.SAMSUNG_TIZEN,
        "3": TVBrand.ANDROID_TV,
        "4": TVBrand.ROKU,
        "5": TVBrand.VIZIO,
    }

    if choice in brand_map:
        selected_brand = brand_map[choice]
        print(f"\n✅ Selected: {selected_brand.display_name}")
        return selected_brand

    # Direct name, brand, or model query (e.g. "sony", "bravia", "the frame", "xiaomi", "tcl")
    catalog_entry = lookup_tv_by_model_or_brand(choice)
    if catalog_entry:
        print(f"\n✅ Recognized: {catalog_entry.display_title} ({catalog_entry.os_display_name})")
        return catalog_entry.os_protocol

    try:
        brand_parsed = TVBrand.from_string(choice)
        print(f"\n✅ Recognized: {brand_parsed.display_name}")
        return brand_parsed
    except ValueError:
        pass

    if choice == "6":
        print("\n🔍 Scanning Wi-Fi network for smart TVs...")
        engine = get_tv_engine()
        devices = engine.discover_tvs(timeout=4.0)
        if not devices:
            print("⚠️ No TVs responded automatically. You can enter an IP address manually.")
            return None
        print(f"Found {len(devices)} TV(s):")
        for i, dev in enumerate(devices, start=1):
            print(f"  {i}. {dev.name} ({dev.brand.display_name}) at {dev.ip}")
        try:
            dev_idx = int(input_func(f"Select TV [1-{len(devices)}]: ").strip()) - 1
            if 0 <= dev_idx < len(devices):
                chosen = devices[dev_idx]
                engine.vault.register_device(chosen, set_active=True)
                print(f"✅ Registered and activated {chosen.name}!")
                return chosen.brand
        except Exception:
            pass

    return None


def get_tv_tools_for_agent(
    engine: Optional[TVAutomationEngine] = None,
) -> List[Dict[str, Any]]:
    """Returns the filtered, high-level intent tools for the AI agent.

    Clutter-free: strictly excludes low-level D-pad arrow keys (up/down/left/right)
    so agent context tokens are preserved.
    """
    engine = engine or get_tv_engine()
    active_device = engine.vault.get_active_device()
    tv_label = f"{active_device.name} ({active_device.brand.display_name})" if active_device else "smart TV"

    # Define tool specifications for OpenAI / Tool-calling agent schemas
    tools = [
        {
            "name": "tv_power",
            "description": f"Turn {tv_label} on or off. State can be 'on' (wakes via Wake-on-LAN) or 'off'.",
            "function": tv_power,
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
                        "description": "Optional TV name or room if multiple TVs are paired",
                    },
                },
                "required": ["state"],
            },
        },
        {
            "name": "tv_play",
            "description": f"Open and play shows, movies, YouTube videos, music, or apps on {tv_label} via direct deep link without arrow navigation.",
            "function": tv_play,
            "parameters": {
                "type": "object",
                "properties": {
                    "title_or_link": {
                        "type": "string",
                        "description": "Show, movie, or song title (e.g. 'Stranger Things', 'Dune 2', 'lofi beats') or direct video URL",
                    },
                    "app": {
                        "type": "string",
                        "description": "Optional streaming platform ('netflix', 'youtube', 'spotify', 'prime', 'disney', 'max')",
                    },
                    "tv": {
                        "type": "string",
                        "description": "Optional TV name or room",
                    },
                },
                "required": ["title_or_link"],
            },
        },
        {
            "name": "tv_search",
            "description": f"Search for content inside an app on {tv_label} directly via in-app search schemas without on-screen keyboard typing.",
            "function": tv_search,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "What to search for",
                    },
                    "app": {
                        "type": "string",
                        "description": "Target app (default: 'youtube')",
                    },
                    "tv": {
                        "type": "string",
                        "description": "Optional TV name or room",
                    },
                },
                "required": ["query"],
            },
        },
        {
            "name": "tv_volume",
            "description": f"Control audio volume or muting on {tv_label}.",
            "function": tv_volume,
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
        },
        {
            "name": "tv_input",
            "description": f"Switch video input on {tv_label} (e.g. 'HDMI 1', 'HDMI 2', 'PlayStation', 'Xbox').",
            "function": tv_input,
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {
                        "type": "string",
                        "description": "Target input or connected device (e.g. 'HDMI 1', 'HDMI 2', 'PlayStation')",
                    },
                    "tv": {
                        "type": "string",
                        "description": "Optional TV name or room",
                    },
                },
                "required": ["source"],
            },
        },
        {
            "name": "tv_status",
            "description": f"Query current power state, volume, and active foreground app on {tv_label}.",
            "function": tv_status,
            "parameters": {
                "type": "object",
                "properties": {
                    "tv": {
                        "type": "string",
                        "description": "Optional TV name or room",
                    },
                },
            },
        },
    ]

    return tools
