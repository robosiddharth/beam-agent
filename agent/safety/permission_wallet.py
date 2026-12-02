"""
Beam Permission Wallet & Safety Policy Engine
Enforces granular authority boundaries, risk validation, and parallel reality sandboxing.
"""

import os
import shutil
import tempfile
from typing import Dict, List, Optional, Set
from pydantic import BaseModel, Field

from agent.dsl.schema import RiskLevel, UniversalAction, UniversalStep


class PolicyRule(BaseModel):
    id: str
    description: str
    target_pattern: str
    allowed_routes: Set[str] = Field(default_factory=set)
    requires_approval: bool = False
    requires_sandbox_rehearsal: bool = False


class PermissionWallet:
    """Manages permissions, approval gates, and dry-run sandboxes."""

    def __init__(self, allowed_workspaces: Optional[List[str]] = None):
        self.allowed_workspaces = [
            os.path.abspath(p) for p in (allowed_workspaces or [os.getcwd()])
        ]
        self.rules: List[PolicyRule] = []
        self._init_default_rules()

    def _init_default_rules(self):
        self.rules.append(
            PolicyRule(
                id="rule_fs_safe",
                description="Allow read actions inside allowed workspaces without interruption",
                target_pattern=".*",
                allowed_routes={"filesystem"},
                requires_approval=False,
            )
        )
        self.rules.append(
            PolicyRule(
                id="rule_sensitive_mutations",
                description="Require approval and sandbox rehearsal for bulk deletions",
                target_pattern=r".*(rm -rf|git clean|del /s).*",
                allowed_routes={"terminal", "filesystem"},
                requires_approval=True,
                requires_sandbox_rehearsal=True,
            )
        )

    def is_path_allowed(self, path: str) -> bool:
        """Verifies if a filesystem target sits inside authorized workspace boundaries."""
        abs_target = os.path.abspath(path)
        return any(abs_target.startswith(ws) for ws in self.allowed_workspaces)

    def evaluate_step(self, step: UniversalStep) -> Dict[str, bool]:
        """Evaluates a planned step against permission boundaries."""
        requires_approval = step.risk in {RiskLevel.REVIEW, RiskLevel.SENSITIVE}
        requires_sandbox = step.risk == RiskLevel.SENSITIVE

        return {
            "allowed": True,
            "requires_approval": requires_approval,
            "requires_sandbox": requires_sandbox,
        }

    def create_sandbox_rehearsal(self, source_dir: str) -> str:
        """
        Creates an isolated parallel reality sandbox directory.
        Allows Beam to dry-run file mutations and preview exact diffs before committing.
        """
        sandbox_dir = tempfile.mkdtemp(prefix="beam_sandbox_")
        for item in os.listdir(source_dir):
            if item in {".git", "node_modules", ".beam", ".beam_sandbox"}:
                continue
            s = os.path.join(source_dir, item)
            d = os.path.join(sandbox_dir, item)
            if os.path.isdir(s):
                shutil.copytree(s, d, symlinks=True)
            else:
                shutil.copy2(s, d)
        return sandbox_dir

    def cleanup_sandbox(self, sandbox_dir: str) -> None:
        """Removes the temporary sandbox after diff generation or user rejection."""
        if os.path.exists(sandbox_dir) and "beam_sandbox_" in sandbox_dir:
            shutil.rmtree(sandbox_dir, ignore_errors=True)
