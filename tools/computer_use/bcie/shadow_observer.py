"""Passive Shadow Observer for BCIE.

Observes actions passing through `handle_computer_use`, converts them to typed
Action IR, computes Canonical World Model state diffs, and writes shadow telemetry
without mutating caller arguments, blocking execution, or introducing latency.
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional

from tools.computer_use.bcie.action_ir import BeamAction
from tools.computer_use.bcie.world_model import (
    ApplicationContext,
    ComputerState,
    ObservationSource,
    UIElementNode,
    make_element_id,
    normalize_role,
)

logger = logging.getLogger(__name__)

# In-memory store of the most recent canonical state per session
_LAST_STATE_BY_SESSION: dict[str, ComputerState] = {}
_MAX_BYTES = 10 * 1024 * 1024  # 10MB rotation cap


def _shadow_log_path() -> Path:
    try:
        from beam_constants import get_beam_home
        base = Path(get_beam_home())
    except Exception:
        base = Path.home() / ".beam"
    return base / "computer_use" / "bcie_shadow.jsonl"


def _extract_elements_from_result(result_payload: Any) -> list[UIElementNode]:
    """Parse UI elements from an AX/verification result string or dict."""
    if not result_payload:
        return []
    
    data: dict[str, Any] = {}
    if isinstance(result_payload, str):
        try:
            data = json.loads(result_payload)
        except Exception:
            return []
    elif isinstance(result_payload, dict):
        data = result_payload

    nodes: list[UIElementNode] = []
    # If standard capture result elements list is present
    raw_elements = data.get("elements") or []
    app = data.get("app") or ""

    for idx, el in enumerate(raw_elements):
        if not isinstance(el, dict):
            continue
        raw_role = el.get("role") or ""
        label = el.get("label") or el.get("name") or ""
        bounds = tuple(el.get("bounds") or (0, 0, 0, 0))
        pid = el.get("pid") or 0
        win_id = el.get("window_id") or 0

        eid = make_element_id(app, pid, win_id, raw_role, label, bounds, idx)
        node = UIElementNode(
            element_id=eid,
            role=normalize_role(raw_role),
            raw_role=raw_role,
            label=label,
            bounds=bounds,
            source=ObservationSource.ACCESSIBILITY,
            app=app,
            pid=pid,
            window_id=win_id,
        )
        nodes.append(node)

    return nodes


def record_shadow_action(
    *,
    backend: Any,
    action: str,
    args: dict[str, Any],
    session_id: str,
    epoch: int,
    result: Any,
    started_at: float,
) -> None:
    """Passively observe a dispatched computer_use action in shadow mode."""
    try:
        duration_ms = int(max(0.0, (time.monotonic() - started_at) * 1000.0))
        sid = session_id or "default"

        # 1. Translate legacy action to typed Action IR
        action_ir = BeamAction.from_legacy_args(
            action=action,
            args=args,
            session_id=sid,
            epoch=epoch,
        )

        # 2. Extract elements & post-state if available in result
        post_elements = _extract_elements_from_result(result)
        app_name = getattr(backend, "_last_app", None) or (args.get("app") or "")
        win_title = getattr(backend, "_last_window_title", None) or ""

        post_state = None
        state_diff_summary = "No elements observed"
        diff_has_changes = False

        prev_state = _LAST_STATE_BY_SESSION.get(sid)
        if post_elements:
            app_ctx = ApplicationContext(app_name=app_name, window_title=win_title)
            post_state = ComputerState(
                epoch=epoch,
                timestamp=time.time(),
                active_app=app_ctx,
                elements=post_elements,
            )
            diff = post_state.diff(prev_state)
            state_diff_summary = diff.summary
            diff_has_changes = diff.has_changes()
            _LAST_STATE_BY_SESSION[sid] = post_state

        # 3. Evaluate 5-tier verification in shadow mode
        from tools.computer_use.bcie.verification import VerificationEngine
        verifier = VerificationEngine()
        verdict = verifier.verify(action_ir, before_state=prev_state, after_state=post_state, extra_context=args)

        # 4. Scan observed UI elements for indirect prompt injection vectors
        from tools.computer_use.bcie.safety import PromptInjectionScanner
        scanner = PromptInjectionScanner()
        screen_threats = []
        for el in post_elements:
            if el.label:
                scan_res = scanner.scan_text(el.label)
                if scan_res.is_injection:
                    screen_threats.append({
                        "element_id": el.element_id,
                        "threat_level": scan_res.threat_level.value,
                        "matched": scan_res.matched_patterns,
                    })

        # 5. Assemble shadow telemetry payload
        log_entry = {
            "ts": time.time(),
            "session_id": sid,
            "epoch": epoch,
            "action_id": action_ir.action_id,
            "operation": action_ir.operation,
            "risk_level": action_ir.risk_level.value,
            "target": action_ir.target,
            "duration_ms": duration_ms,
            "diff_summary": state_diff_summary,
            "diff_has_changes": diff_has_changes,
            "elements_observed": len(post_elements),
            "screen_threats": screen_threats,
            "idempotency_key": action_ir.idempotency_key,
            "verification": verdict.to_dict(),
        }

        # 4. Append to JSONL log
        log_file = _shadow_log_path()
        log_file.parent.mkdir(parents=True, exist_ok=True)
        if log_file.exists() and log_file.stat().st_size > _MAX_BYTES:
            try:
                log_file.unlink()
            except OSError:
                pass

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry) + "\n")

        # 5. Persist to DurableTaskStore if task_id is present
        if action_ir.task_id and action_ir.task_id != "default_task":
            try:
                from tools.computer_use.bcie.runtime import DurableTaskStore
                store = DurableTaskStore()
                store.record_action_dispatch(action_ir, status="dispatched")
                store.commit_action_result(action_ir.action_id, status=verdict.status.value, verification=verdict.to_dict())
                for ev in verdict.evidence:
                    store.record_evidence(action_ir.task_id, action_ir.action_id, ev)
            except Exception as _store_err:
                logger.debug("bcie shadow store skipped: %s", _store_err)

    except Exception as exc:
        # Shadow observer must NEVER bubble exceptions to caller
        logger.debug("bcie shadow observer exception: %s", exc)


def get_last_shadow_state(session_id: str) -> Optional[ComputerState]:
    """Retrieve the cached canonical state for a session (for testing/inspection)."""
    return _LAST_STATE_BY_SESSION.get(session_id or "default")


def clear_shadow_state() -> None:
    """Clear in-memory shadow states (test fixture helper)."""
    _LAST_STATE_BY_SESSION.clear()
