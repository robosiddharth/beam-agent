"""Owner-only audit journal for Computer Use actions.

One JSONL row per dispatched action under ``<beam home>/computer_use/audit.jsonl``.
The journal is deliberately local and small: it answers "what did the agent do to my
desktop, and when?" without shipping keystrokes or typed secrets off the machine.
Typed text and ``set_value`` payloads are stored as length + sha256, never verbatim.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

_MAX_BYTES = 5 * 1024 * 1024
_TEXT_KEYS = ("text", "value")


def _journal_path() -> Path:
    from beam_constants import get_beam_home

    return Path(get_beam_home()) / "computer_use" / "audit.jsonl"


def _secure_dir(path: Path) -> None:
    """Best-effort 0700; the capture-cache helper owns the full policy but audit must
    never fail because a platform cannot express the mode."""
    try:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name != "nt":
            os.chmod(path, 0o700)
    except OSError:
        pass


def _rotate(path: Path) -> None:
    try:
        if path.exists() and path.stat().st_size >= _MAX_BYTES:
            os.replace(path, path.with_suffix(path.suffix + ".1"))
    except OSError:
        pass


def _redacted(args: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in ("app", "element", "coordinate", "keys", "direction", "amount", "window_id", "pid"):
        if key in args:
            out[key] = args[key]
    for key in _TEXT_KEYS:
        value = args.get(key)
        if value is None:
            continue
        text = str(value)
        out[f"{key}_len"] = len(text)
        out[f"{key}_sha256"] = hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()[:16]
    return out


def _result_fields(result: Any) -> dict[str, Any]:
    """Best-effort ok/effect/code from a JSON string or dict result."""
    payload = result
    if isinstance(result, str):
        try:
            payload = json.loads(result)
        except (TypeError, ValueError):
            return {}
    if not isinstance(payload, dict):
        return {}
    return {k: payload[k] for k in ("ok", "effect", "code", "verified") if k in payload}


def record(
    *,
    action: str,
    args: dict[str, Any],
    session_id: Optional[str],
    delivery_mode: Optional[str],
    result: Any,
    started_at: float,
) -> None:
    """Append one audit row. Never raises: the journal must not break an action."""
    try:
        from tools.computer_use.settings import audit_journal_enabled

        if not audit_journal_enabled():
            return
        path = _journal_path()
        _secure_dir(path.parent)
        _rotate(path)
        row = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "id": uuid.uuid4().hex,
            "session": session_id or "",
            "action": action,
            "delivery_mode": delivery_mode or "",
            "duration_ms": int((time.monotonic() - started_at) * 1000),
            "target": _redacted(args),
            **_result_fields(result),
        }
        line = json.dumps(row, separators=(",", ":"), ensure_ascii=False) + "\n"
        # O_APPEND keeps concurrent sessions from interleaving partial rows; 0600 keeps the
        # journal as private as the screenshots it describes.
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
        fd = os.open(path, flags, 0o600)
        try:
            os.write(fd, line.encode("utf-8"))
        finally:
            os.close(fd)
    except Exception:  # pragma: no cover - journal failure is never user-facing
        logger.debug("computer_use audit journal write failed", exc_info=True)
