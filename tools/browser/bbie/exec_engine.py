"""Bounded Execution Engine for `browser_exec` scripts in BBIE.

Sequentially dispatches validated BrowserAction sequences within strict bounds:
- Max 15 actions per script
- 30-second wall-clock execution timeout
- Centralized execution authority enforcing safety firewall, SSRF guards, and human takeover fences
- Post-action verification and audit logging
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from tools.browser.bbie.action_ir import (
    AdaptiveActionRouter,
    BrowserAction,
    BrowserCommandType,
    BrowserRiskLevel,
)
from tools.browser.bbie.exec_ast import (
    SecurityValidationError,
    parse_and_validate_browser_script,
)
from tools.browser.bbie.safety import WebSafetyVerdict, WebSecurityFirewall
from tools.browser.bbie.verification import (
    BrowserVerificationEngine,
    BrowserVerificationStatus,
    BrowserVerificationVerdict,
)
from tools.browser.bbie.world_model import BrowserWorkspace, TabState

logger = logging.getLogger(__name__)

# Execution bounds
MAX_ACTIONS_PER_SCRIPT = 15
SCRIPT_TIMEOUT_SECONDS = 30.0


@dataclass
class BrowserExecResult:
    """The complete outcome of executing a bounded browser_exec script."""

    ok: bool
    executed_count: int
    total_count: int
    actions: list[BrowserAction] = field(default_factory=list)
    results: list[Any] = field(default_factory=list)
    verdict: Optional[BrowserVerificationVerdict] = None
    error: Optional[str] = None
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "executed_count": self.executed_count,
            "total_count": self.total_count,
            "actions": [a.to_dict() for a in self.actions],
            "results": self.results,
            "verdict": self.verdict.to_dict() if self.verdict else None,
            "error": self.error,
            "duration_ms": round(self.duration_ms, 2),
        }


def execute_browser_script(
    code: str,
    *,
    task_id: str = "default_task",
    session_id: str = "default",
    tab_id: str = "tab_1",
    tab_state: Optional[TabState] = None,
    workspace: Optional[BrowserWorkspace] = None,
    dispatch_fn: Optional[Callable[[str, list[str]], Any]] = None,
    is_human_lease_active: bool = False,
) -> BrowserExecResult:
    """Validate, firewall, and execute a bounded Python script for browser automation."""
    started_at = time.monotonic()

    # 1. Parse and validate AST security
    try:
        actions = parse_and_validate_browser_script(
            code,
            task_id=task_id,
            tab_id=tab_id,
        )
    except SecurityValidationError as exc:
        return BrowserExecResult(
            ok=False,
            executed_count=0,
            total_count=0,
            error=f"Security Validation Failed: {exc}",
            duration_ms=(time.monotonic() - started_at) * 1000.0,
        )
    except Exception as exc:
        return BrowserExecResult(
            ok=False,
            executed_count=0,
            total_count=0,
            error=f"Script Parse Error: {exc}",
            duration_ms=(time.monotonic() - started_at) * 1000.0,
        )

    if not actions:
        return BrowserExecResult(
            ok=True,
            executed_count=0,
            total_count=0,
            duration_ms=(time.monotonic() - started_at) * 1000.0,
        )

    if len(actions) > MAX_ACTIONS_PER_SCRIPT:
        return BrowserExecResult(
            ok=False,
            executed_count=0,
            total_count=len(actions),
            error=f"Script contains {len(actions)} actions, exceeding limit of {MAX_ACTIONS_PER_SCRIPT}.",
            duration_ms=(time.monotonic() - started_at) * 1000.0,
        )

    # 2. Sequential execution
    executed_results: list[Any] = []
    executed_actions: list[BrowserAction] = []
    verifier = BrowserVerificationEngine()
    last_verdict: Optional[BrowserVerificationVerdict] = None

    for idx, action in enumerate(actions):
        # Enforce wall-clock timeout
        elapsed = time.monotonic() - started_at
        if elapsed > SCRIPT_TIMEOUT_SECONDS:
            return BrowserExecResult(
                ok=False,
                executed_count=idx,
                total_count=len(actions),
                actions=executed_actions,
                results=executed_results,
                error=f"Script timed out after {SCRIPT_TIMEOUT_SECONDS}s.",
                duration_ms=elapsed * 1000.0,
            )

        # Action Safety & Human Takeover Fencing
        safety_verdict = WebSecurityFirewall.validate_action_safety(
            action, is_human_lease_active=is_human_lease_active
        )
        if not safety_verdict.allowed:
            return BrowserExecResult(
                ok=False,
                executed_count=idx,
                total_count=len(actions),
                actions=executed_actions,
                results=executed_results,
                error=safety_verdict.rejection_reason or "Action rejected by safety firewall.",
                duration_ms=(time.monotonic() - started_at) * 1000.0,
            )

        if safety_verdict.requires_approval and not action.requires_approval:
            return BrowserExecResult(
                ok=False,
                executed_count=idx,
                total_count=len(actions),
                actions=executed_actions,
                results=executed_results,
                error=f"Action '{action.command.value}' is classified as CRITICAL and requires user approval before execution.",
                duration_ms=(time.monotonic() - started_at) * 1000.0,
            )

        # Translate to CLI arguments
        cmd, cli_args = AdaptiveActionRouter.to_agent_browser_cli(action, tab=tab_state)

        # Dispatch via callback or simulated dispatch
        step_result: Any = None
        if dispatch_fn:
            try:
                step_result = dispatch_fn(cmd, cli_args)
            except Exception as exc:
                return BrowserExecResult(
                    ok=False,
                    executed_count=idx,
                    total_count=len(actions),
                    actions=executed_actions,
                    results=executed_results,
                    error=f"Dispatch failed on step {idx + 1} ({cmd}): {exc}",
                    duration_ms=(time.monotonic() - started_at) * 1000.0,
                )
        else:
            step_result = {"success": True, "command": cmd, "args": cli_args}

        executed_results.append(step_result)
        executed_actions.append(action)

        # Verify step outcome
        last_verdict = verifier.verify_action(
            command=cmd,
            raw_result=step_result,
            after_state=tab_state,
        )

        if not last_verdict.is_verified and last_verdict.status != BrowserVerificationStatus.NOT_APPLICABLE:
            return BrowserExecResult(
                ok=False,
                executed_count=idx + 1,
                total_count=len(actions),
                actions=executed_actions,
                results=executed_results,
                verdict=last_verdict,
                error=f"Step {idx + 1} verification failed: {last_verdict.reconciliation_hint or 'Postcondition failed'}",
                duration_ms=(time.monotonic() - started_at) * 1000.0,
            )

    return BrowserExecResult(
        ok=True,
        executed_count=len(executed_actions),
        total_count=len(actions),
        actions=executed_actions,
        results=executed_results,
        verdict=last_verdict,
        duration_ms=(time.monotonic() - started_at) * 1000.0,
    )
