from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

MCP_ACTIONS = ("install", "enable", "authorize")
ALL_ACTIONS = MCP_ACTIONS

_TARGET_FIELDS = frozenset({"name", "mcp"})


def normalize_targets(raw: Any) -> tuple[list[str], Optional[str]]:
    if raw is None:
        return [], None
    if isinstance(raw, (str, dict)):
        raw = [raw]
    if not isinstance(raw, list):
        return [], "'connectors' must be a list of {\"name\": \"<server>\", \"mcp\": true} objects."
    mcp: list[str] = []
    for item in raw:
        if isinstance(item, dict):
            unknown = sorted(set(item) - _TARGET_FIELDS)
            if unknown:
                return [], (
                    f"unknown target field(s) {', '.join(unknown)}: a target is "
                    "{\"name\": \"<server>\", \"mcp\": true}. Transport, URLs and credentials "
                    "come from the catalog manifest, never from the call."
                )
            name = str(item.get("name") or "").strip().lower()
            is_mcp = bool(item.get("mcp", True))
        else:
            name, is_mcp = str(item or "").strip().lower(), True
        if not name:
            return [], "every target needs a non-empty 'name'."
        if not is_mcp:
            return [], (
                f"Hosted connectors have been removed; pass {{\"name\": \"{name}\", \"mcp\": true}} "
                "for a local MCP server."
            )
        if name not in mcp:
            mcp.append(name)
    return mcp, None


def validate_action(action: str, mcp: list[str]) -> Optional[str]:
    if action not in MCP_ACTIONS:
        return f"action must be one of {', '.join(MCP_ACTIONS)}."
    if not mcp:
        return (
            f"'{action}' requires 'connectors': the MCP server name(s), e.g. "
            "[{\"name\": \"linear\", \"mcp\": true}]."
        )
    return None


def catalog_names() -> set[str]:
    try:
        from beam_cli.mcp_catalog import list_catalog

        return {e.name for e in list_catalog()}
    except Exception as exc:
        logger.debug("MCP catalog for the routing check failed: %s", exc)
        return set()
