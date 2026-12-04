"""
Beam Intent Compiler
Translates high-level natural language goals into a structured, typed ExecutionPlan.
Applies the Deterministic Execution Hierarchy:
Filesystem > Terminal > API > UIA > DOM > OCR > Vision > LLM
"""

import os
import re
import time
import uuid
from typing import Dict, List, Optional

from agent.dsl.schema import (
    ActionOperation,
    CostEstimate,
    ExecutionPlan,
    ExecutionRoute,
    RiskLevel,
    StateAssertion,
    StateAssertionKind,
    UniversalAction,
    UniversalStep,
)

# High-consequence patterns that trigger Sensitive risk classification
SENSITIVE_PATTERNS = [
    r"\brm\s+-rf\b",
    r"\bdel\s+/[fFqQsS]\b",
    r"\bformat\b",
    r"\bgit\s+push\s+.*--force\b",
    r"\bgit\s+reset\s+--hard\b",
    r"\bdrop\s+(table|database)\b",
    r"\bdelete\s+from\b",
    r"\bchmod\s+777\b",
    r"\bkill\s+-9\b",
]

REVIEW_PATTERNS = [
    r"\bgit\s+(commit|push|checkout|merge|rebase)\b",
    r"\bnpm\s+(publish|install|update)\b",
    r"\bpip\s+(install|uninstall)\b",
    r"\bcurl\s+-X\s+(POST|PUT|DELETE|PATCH)\b",
    r"\bwrite\b",
    r"\bmodify\b",
    r"\bupdate\b",
]


class IntentCompiler:
    """Compiles natural language goals into structured ExecutionPlans."""

    def __init__(self, workspace_root: Optional[str] = None):
        self.workspace_root = workspace_root or os.getcwd()

    def classify_risk(self, command_or_action: str) -> RiskLevel:
        """Determines the risk classification tier for an action."""
        lower = command_or_action.lower()
        for pattern in SENSITIVE_PATTERNS:
            if re.search(pattern, lower):
                return RiskLevel.SENSITIVE

        for pattern in REVIEW_PATTERNS:
            if re.search(pattern, lower):
                return RiskLevel.REVIEW

        return RiskLevel.SAFE

    def compile_goal(self, goal: str, context: Optional[dict] = None) -> ExecutionPlan:
        """
        Compiles an intent/goal into a discrete execution plan.
        Uses deterministic pattern resolution before falling back to model-assisted planning.
        """
        plan_id = f"plan_{uuid.uuid4().hex[:8]}"
        steps: list[UniversalStep] = []
        lower_goal = goal.strip().lower()

        # Route 1: Clean/Purge Workspace
        if any(k in lower_goal for k in ["clean untracked", "clean workspace", "git clean"]):
            steps.append(
                UniversalStep(
                    id=f"{plan_id}_step_1",
                    goal="Inspect repository status",
                    route=ExecutionRoute.TERMINAL,
                    risk=RiskLevel.SAFE,
                    action=UniversalAction(target="git status --porcelain", operation=ActionOperation.EXEC),
                    post_conditions=[
                        StateAssertion(kind=StateAssertionKind.EXIT_CODE, target="git status", expected=0)
                    ],
                )
            )
            steps.append(
                UniversalStep(
                    id=f"{plan_id}_step_2",
                    goal="Remove untracked artifacts with backup rehearsal",
                    route=ExecutionRoute.TERMINAL,
                    risk=RiskLevel.REVIEW,
                    action=UniversalAction(target="git clean -fd", operation=ActionOperation.EXEC),
                    reversal_action=UniversalAction(target="git checkout -- .", operation=ActionOperation.EXEC),
                )
            )

        # Route 2: Build / Test Verification
        elif any(k in lower_goal for k in ["run build", "build desktop", "typecheck"]):
            steps.append(
                UniversalStep(
                    id=f"{plan_id}_step_1",
                    goal="Execute typecheck across all project packages",
                    route=ExecutionRoute.TERMINAL,
                    risk=RiskLevel.SAFE,
                    action=UniversalAction(target="npm run typecheck", operation=ActionOperation.EXEC),
                    post_conditions=[
                        StateAssertion(kind=StateAssertionKind.EXIT_CODE, target="npm run typecheck", expected=0)
                    ],
                )
            )

        # Route 3: Generic / Open-ended Goal -> Formulate Baseline Sub-Goals
        else:
            # Baseline inspection step via Filesystem/Terminal
            steps.append(
                UniversalStep(
                    id=f"{plan_id}_step_1",
                    goal=f"Inspect system state and context for: {goal}",
                    route=ExecutionRoute.FILESYSTEM,
                    risk=RiskLevel.SAFE,
                    action=UniversalAction(target=self.workspace_root, operation=ActionOperation.READ),
                )
            )
            # High-level execution step
            risk = self.classify_risk(goal)
            steps.append(
                UniversalStep(
                    id=f"{plan_id}_step_2",
                    goal=goal,
                    route=ExecutionRoute.TERMINAL if any(k in lower_goal for k in ["run", "exec", "test", "git", "install"]) else ExecutionRoute.MODEL,
                    risk=risk,
                    action=UniversalAction(target=goal, operation=ActionOperation.EXEC),
                )
            )

        # Estimate tokens and latency
        total_tokens = sum(0 if s.route != ExecutionRoute.MODEL else 1500 for s in steps)
        total_latency = sum(50 if s.route == ExecutionRoute.FILESYSTEM else 200 if s.route == ExecutionRoute.TERMINAL else 2500 for s in steps)

        return ExecutionPlan(
            id=plan_id,
            goal=goal,
            steps=steps,
            created_at=int(time.time() * 1000),
            cost_estimate=CostEstimate(
                estimated_tokens=total_tokens,
                estimated_latency_ms=total_latency,
            ),
        )
