"""Resolved Computer Use preferences shared by the tool, the desktop status card and the
``config.get``/``config.set`` gateway methods.

The values live in ``computer_use.*`` in config.yaml. ``load_config()`` deep-merges
``DEFAULT_CONFIG``, so a missing key already reads as its default here; this module only
normalises the value and keeps every consumer on the same interpretation.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

DELIVERY_MODES = ("foreground", "background")

DEFAULTS: dict[str, Any] = {
    "default_delivery_mode": "foreground",
    "hud_auto_open": True,
    "verify_after_actions": True,
    "audit_journal": True,
    "max_actions_per_minute": 120,
    "bcie_shadow_mode": True,
    "bcie_exec_enabled": True,
}


def _section() -> dict[str, Any]:
    """The merged ``computer_use`` block; unreadable config fails to the documented defaults."""
    try:
        from beam_cli.config import load_config

        section = (load_config() or {}).get("computer_use")
    except Exception:
        section = None
    return section if isinstance(section, dict) else {}


def normalize_delivery_mode(value: Any) -> Optional[str]:
    """``foreground``/``background`` (case-insensitive), else None for an invalid value."""
    mode = str(value or "").strip().lower()
    return mode if mode in DELIVERY_MODES else None


def _bool(section: dict[str, Any], key: str) -> bool:
    value = section.get(key, DEFAULTS[key])
    if isinstance(value, str):
        return value.strip().lower() not in {"", "0", "false", "no", "off"}
    return bool(value)


def _positive_int(section: dict[str, Any], key: str) -> int:
    try:
        return max(0, int(section.get(key, DEFAULTS[key])))
    except (TypeError, ValueError):
        return int(DEFAULTS[key])


def computer_use_settings() -> dict[str, Any]:
    """The settings payload the desktop card renders and the tool consumes."""
    section = _section()
    return {
        "default_delivery_mode": normalize_delivery_mode(
            section.get("default_delivery_mode", DEFAULTS["default_delivery_mode"])
        )
        or str(DEFAULTS["default_delivery_mode"]),
        "hud_auto_open": _bool(section, "hud_auto_open"),
        "verify_after_actions": _bool(section, "verify_after_actions"),
        "audit_journal": _bool(section, "audit_journal"),
        "max_actions_per_minute": _positive_int(section, "max_actions_per_minute"),
        "bcie_shadow_mode": _bool(section, "bcie_shadow_mode"),
        "bcie_exec_enabled": _bool(section, "bcie_exec_enabled"),
    }


def default_delivery_mode() -> str:
    return str(computer_use_settings()["default_delivery_mode"])


def hud_auto_open() -> bool:
    return bool(computer_use_settings()["hud_auto_open"])


def verify_after_actions() -> bool:
    return bool(computer_use_settings()["verify_after_actions"])


def audit_journal_enabled() -> bool:
    return bool(computer_use_settings()["audit_journal"])


def max_actions_per_minute() -> int:
    return int(computer_use_settings()["max_actions_per_minute"])


def bcie_shadow_mode() -> bool:
    return bool(computer_use_settings()["bcie_shadow_mode"])


def bcie_exec_enabled() -> bool:
    return bool(computer_use_settings()["bcie_exec_enabled"])
