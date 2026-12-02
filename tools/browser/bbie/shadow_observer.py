"""Passive Shadow Observer for BBIE.

Monitors browser commands, tracks tab transitions and reference generations in the
Browser World Model, and logs telemetry without introducing latency or altering tool returns.
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from tools.browser.bbie.world_model import (
    BrowserStateDiff,
    BrowserWorkspace,
    TabRole,
    TabState,
)

logger = logging.getLogger(__name__)

# Cached workspaces keyed by session_id
_WORKSPACES_BY_SESSION: Dict[str, BrowserWorkspace] = {}
_MAX_SHADOW_LOG_BYTES = 10 * 1024 * 1024  # 10 MB rotation cap


def _get_shadow_log_path() -> Path:
    try:
        from beam_constants import get_beam_home
        base = Path(get_beam_home())
    except Exception:
        base = Path.home() / ".beam"
    return base / "browser" / "bbie_shadow.jsonl"


def get_or_create_workspace(
    session_id: str = "default",
    task_id: str = "default_task",
    backend: str = "local",
) -> BrowserWorkspace:
    """Retrieve or initialize the BrowserWorkspace for a session."""
    sid = session_id or "default"
    if sid not in _WORKSPACES_BY_SESSION:
        _WORKSPACES_BY_SESSION[sid] = BrowserWorkspace(
            session_id=sid,
            task_id=task_id or "default_task",
            backend=backend or "local",
        )
    return _WORKSPACES_BY_SESSION[sid]


def get_cached_workspace(session_id: str) -> Optional[BrowserWorkspace]:
    return _WORKSPACES_BY_SESSION.get(session_id or "default")


def clear_shadow_workspaces() -> None:
    """Clear in-memory shadow states (test fixture helper)."""
    _WORKSPACES_BY_SESSION.clear()


def record_browser_shadow_command(
    *,
    command: str,
    args: Dict[str, Any],
    session_id: str,
    task_id: str,
    result: Any,
    started_at: float,
) -> None:
    """Passively observe a dispatched browser command in shadow mode."""
    try:
        duration_ms = int(max(0.0, (time.monotonic() - started_at) * 1000.0))
        sid = session_id or "default"
        workspace = get_or_create_workspace(sid, task_id)

        # Clone previous state for diffing
        prev_workspace = workspace.clone()

        # Parse command outcomes and update workspace
        parsed_result: Dict[str, Any] = {}
        if isinstance(result, str):
            try:
                parsed_result = json.loads(result)
            except Exception:
                pass
        elif isinstance(result, dict):
            parsed_result = result

        tab_id = args.get("tab_id") or workspace.active_tab_id or "tab_1"
        url = args.get("url") or parsed_result.get("url") or ""
        title = parsed_result.get("title") or ""

        if command in {"open", "navigate", "browser_navigate"} and url:
            workspace.add_or_update_tab(
                tab_id=tab_id,
                url=url,
                title=title,
                role=TabRole.PRIMARY,
                make_active=True,
            )
        elif command in {"snapshot", "browser_snapshot"}:
            elements = parsed_result.get("elements") or []
            if elements and isinstance(elements, list):
                workspace.register_elements_from_snapshot(tab_id, elements)
        elif command in {"tab_switch", "switch_tab"}:
            target_tab = args.get("target_tab") or tab_id
            workspace.switch_tab(target_tab)

        # Compute state delta
        diff = workspace.diff(prev_workspace)

        log_entry = {
            "ts": time.time(),
            "session_id": sid,
            "task_id": task_id,
            "command": command,
            "args": args,
            "duration_ms": duration_ms,
            "active_tab": workspace.active_tab_id,
            "open_tabs_count": len(workspace.tabs),
            "diff_summary": diff.summary,
            "has_changes": diff.has_changes(),
            "success": parsed_result.get("success", parsed_result.get("ok", True)),
        }

        # Write to JSONL
        log_file = _get_shadow_log_path()
        log_file.parent.mkdir(parents=True, exist_ok=True)
        if log_file.exists() and log_file.stat().st_size > _MAX_SHADOW_LOG_BYTES:
            try:
                log_file.unlink()
            except OSError:
                pass

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry) + "\n")

    except Exception as exc:
        # Shadow observer must NEVER bubble exceptions to callers
        logger.debug("bbie shadow observer exception: %s", exc)
