"""Bounded Execution Engine for `computer_exec` scripts.

Executes validated BeamAction sequences through the SAME centralized execution
authority as `computer_use`: rate limiter, human takeover fence, approvals,
dispatch, verification, and audit logging.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable, Dict, List, Optional

from tools.computer_use.bcie.action_ir import BeamAction, RiskLevel
from tools.computer_use.bcie.exec_ast import SecurityValidationError, parse_and_validate_exec_script
from tools.computer_use.bcie.safety import ActionFirewall, SafetyVerdict
from tools.computer_use.bcie.verification import VerificationEngine, VerificationStatus, VerificationVerdict

logger = logging.getLogger(__name__)

# Execution limits
MAX_ACTIONS_PER_SCRIPT = 15
SCRIPT_TIMEOUT_SECONDS = 30.0


class ScriptExecutionError(Exception):
    def __init__(self, message: str, code: str = "execution_failed", details: Optional[dict[str, Any]] = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def execute_script(
    code: str,
    *,
    backend: Any,
    session_id: str = "",
    epoch: int = 0,
    fence_fn: Optional[Callable[[], None]] = None,
    task_id: str = "",
    dispatch_fn: Optional[Callable[..., Any]] = None,
    budget_check_fn: Optional[Callable[[str], bool]] = None,
    approval_check_fn: Optional[Callable[[str, dict[str, Any]], Optional[str]]] = None,
    audit_record_fn: Optional[Callable[..., None]] = None,
) -> dict[str, Any]:
    """Parse, validate, and execute a bounded computer_exec script."""
    started_at = time.monotonic()
    sid = session_id or "default"

    # 1. Parse and validate AST security
    try:
        actions = parse_and_validate_exec_script(
            code,
            session_id=sid,
            epoch=epoch,
            task_id=task_id,
        )
    except SecurityValidationError as exc:
        return {
            "ok": False,
            "error": str(exc),
            "code": "security_validation_failed",
            "executed_count": 0,
            "total_count": 0,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Script parse error: {exc}",
            "code": "parse_error",
            "executed_count": 0,
            "total_count": 0,
        }

    if not actions:
        return {
            "ok": True,
            "message": "Empty script; no actions to execute.",
            "executed_count": 0,
            "total_count": 0,
        }

    if len(actions) > MAX_ACTIONS_PER_SCRIPT:
        return {
            "ok": False,
            "error": f"Script contains {len(actions)} actions, exceeding limit of {MAX_ACTIONS_PER_SCRIPT}.",
            "code": "action_limit_exceeded",
            "executed_count": 0,
            "total_count": len(actions),
        }

    # 2. Sequential execution through Beam execution authority
    verifier = VerificationEngine()
    firewall = ActionFirewall()
    executed_ids: list[str] = []
    last_verdict: Optional[VerificationVerdict] = None

    for idx, action in enumerate(actions):
        # Enforce script wall-clock timeout
        if time.monotonic() - started_at > SCRIPT_TIMEOUT_SECONDS:
            return {
                "ok": False,
                "error": f"Script execution timed out after {SCRIPT_TIMEOUT_SECONDS} seconds.",
                "code": "script_timeout",
                "executed_count": idx,
                "total_count": len(actions),
                "completed_actions": executed_ids,
            }

        # Action Firewall & Injection Defense
        safety_verdict = firewall.validate_action(action)
        if not safety_verdict.allowed:
            return {
                "ok": False,
                "error": safety_verdict.rejection_reason or "Action blocked by safety firewall.",
                "code": "safety_violation",
                "executed_count": idx,
                "total_count": len(actions),
                "completed_actions": executed_ids,
                "threats_detected": safety_verdict.threats_detected,
            }

        # Check Human Takeover Fence
        if fence_fn:
            try:
                fence_fn()
            except Exception as exc:
                return {
                    "ok": False,
                    "error": str(exc),
                    "code": "human_has_control",
                    "executed_count": idx,
                    "total_count": len(actions),
                    "completed_actions": executed_ids,
                }

        # Check Action Budget Rate Limiter
        if budget_check_fn and action.risk_level == RiskLevel.DESTRUCTIVE:
            if budget_check_fn(sid):
                return {
                    "ok": False,
                    "error": "Session hit input action budget limit.",
                    "code": "action_budget_exceeded",
                    "executed_count": idx,
                    "total_count": len(actions),
                    "completed_actions": executed_ids,
                }

        # Prepare legacy arguments for backend dispatch
        dispatch_args = dict(action.arguments)
        if action.target.get("coordinates"):
            dispatch_args["coordinate"] = action.target["coordinates"]
        if action.target.get("app"):
            dispatch_args["app"] = action.target["app"]
        if not dispatch_args.get("delivery_mode"):
            dispatch_args["delivery_mode"] = "foreground"

        # Check Approval Scope if required (by risk level or safety firewall verdict)
        if approval_check_fn and (action.risk_level in {RiskLevel.DESTRUCTIVE, RiskLevel.IRREVERSIBLE} or safety_verdict.requires_approval):
            err = approval_check_fn(action.operation, dispatch_args)
            if err is not None:
                return {
                    "ok": False,
                    "error": f"Approval required for {action.operation}",
                    "code": "approval_required",
                    "executed_count": idx,
                    "total_count": len(actions),
                    "completed_actions": executed_ids,
                }

        # Execute dispatch
        action_started_at = time.monotonic()
        try:
            if dispatch_fn:
                raw_result = dispatch_fn(
                    backend,
                    action.operation,
                    dispatch_args,
                    fence=fence_fn,
                    session_id=sid,
                )
            else:
                raw_result = json.dumps({"ok": True, "action": action.operation})
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Dispatch error at step {idx + 1} ({action.operation}): {exc}",
                "code": "dispatch_error",
                "executed_count": idx,
                "total_count": len(actions),
                "completed_actions": executed_ids,
            }

        # Re-check fence after dispatch
        if fence_fn:
            try:
                fence_fn()
            except Exception as exc:
                return {
                    "ok": False,
                    "error": str(exc),
                    "code": "human_has_control",
                    "executed_count": idx,
                    "total_count": len(actions),
                    "completed_actions": executed_ids,
                }

        # Evaluate Postcondition Verification
        last_verdict = verifier.verify(action, extra_context=dispatch_args)
        if last_verdict.status == VerificationStatus.FAILED:
            return {
                "ok": False,
                "error": f"Verification failed at step {idx + 1} ({action.operation}): {last_verdict.reconciliation_hint}",
                "code": "verification_failed",
                "executed_count": idx,
                "total_count": len(actions),
                "completed_actions": executed_ids,
                "verification": last_verdict.to_dict(),
            }

        # Record to Audit Journal
        if audit_record_fn:
            try:
                audit_record_fn(
                    action=action.operation,
                    args=dispatch_args,
                    session_id=sid,
                    delivery_mode=dispatch_args.get("delivery_mode"),
                    result=raw_result,
                    started_at=action_started_at,
                )
            except Exception as exc:
                logger.debug("exec_engine: audit record skipped: %s", exc)

        # Record to Durable Store if task_id is present
        if task_id:
            try:
                from tools.computer_use.bcie.runtime import DurableTaskStore
                store = DurableTaskStore()
                store.record_action_dispatch(action, status="completed")
                store.commit_action_result(action.action_id, status=last_verdict.status.value, verification=last_verdict.to_dict())
                for ev in last_verdict.evidence:
                    store.record_evidence(task_id, action.action_id, ev)
            except Exception as _ds_err:
                logger.debug("exec_engine: durable store record skipped: %s", _ds_err)

        executed_ids.append(action.action_id)

    return {
        "ok": True,
        "executed_count": len(actions),
        "total_count": len(actions),
        "completed_actions": executed_ids,
        "verification": last_verdict.to_dict() if last_verdict else None,
        "duration_ms": round((time.monotonic() - started_at) * 1000.0, 2),
    }
