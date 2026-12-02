"""Task Contract and Intent Compiler for BCIE.

Compiles user requests into structured, persistent contracts with explicit
invariants, constraints, completion criteria, and milestone dependencies.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from tools.computer_use.bcie.verification import EvidenceRecord


class CriterionStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    VERIFIED = "verified"
    FAILED = "failed"


@dataclass
class CompletionCriterion:
    """A discrete, verifiable condition required for task completion."""

    criterion_id: str
    description: str
    status: CriterionStatus = CriterionStatus.PENDING
    evidence: List[EvidenceRecord] = field(default_factory=list)
    verified_at: Optional[float] = None

    def mark_verified(self, evidence: List[EvidenceRecord]) -> None:
        self.status = CriterionStatus.VERIFIED
        self.evidence.extend(evidence)
        self.verified_at = time.time()

    def mark_failed(self, reason: str) -> None:
        self.status = CriterionStatus.FAILED

    def to_dict(self) -> Dict[str, Any]:
        return {
            "criterion_id": self.criterion_id,
            "description": self.description,
            "status": self.status.value,
            "evidence": [e.to_dict() for e in self.evidence],
            "verified_at": self.verified_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> CompletionCriterion:
        return cls(
            criterion_id=data.get("criterion_id", f"crit_{uuid.uuid4().hex[:8]}"),
            description=data.get("description", ""),
            status=CriterionStatus(data.get("status", "pending")),
            verified_at=data.get("verified_at"),
        )


@dataclass
class TaskConstraint:
    """An invariant rule that must not be violated during execution."""

    name: str
    description: str
    prohibited_actions: List[str] = field(default_factory=list)
    enforced: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "prohibited_actions": self.prohibited_actions,
            "enforced": self.enforced,
        }


@dataclass
class TaskContract:
    """The persistent, immutable contract governing an autonomous task session."""

    task_id: str
    goal: str                                   # The high-level north star objective
    raw_prompt: str                             # Original user instruction
    environment: List[str] = field(default_factory=list)  # Target applications e.g. ["Excel", "Finder"]
    constraints: List[TaskConstraint] = field(default_factory=list)
    criteria: List[CompletionCriterion] = field(default_factory=list)
    max_steps: int = 100
    timeout_seconds: float = 3600.0             # 1 hour default
    created_at: float = field(default_factory=time.time)
    completed_at: Optional[float] = None
    status: str = "active"                       # active, completed, failed, interrupted

    def is_completed(self) -> bool:
        if not self.criteria:
            return False
        return all(c.status == CriterionStatus.VERIFIED for c in self.criteria)

    def progress_fraction(self) -> float:
        if not self.criteria:
            return 0.0
        verified = sum(1 for c in self.criteria if c.status == CriterionStatus.VERIFIED)
        return verified / len(self.criteria)

    def get_criterion(self, criterion_id: str) -> Optional[CompletionCriterion]:
        for c in self.criteria:
            if c.criterion_id == criterion_id:
                return c
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "goal": self.goal,
            "raw_prompt": self.raw_prompt,
            "environment": self.environment,
            "constraints": [c.to_dict() for c in self.constraints],
            "criteria": [c.to_dict() for c in self.criteria],
            "max_steps": self.max_steps,
            "timeout_seconds": self.timeout_seconds,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "status": self.status,
            "progress": round(self.progress_fraction(), 3),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> TaskContract:
        criteria = [CompletionCriterion.from_dict(c) for c in data.get("criteria", [])]
        constraints = [
            TaskConstraint(
                name=c.get("name", ""),
                description=c.get("description", ""),
                prohibited_actions=c.get("prohibited_actions", []),
                enforced=c.get("enforced", True),
            )
            for c in data.get("constraints", [])
        ]
        return cls(
            task_id=data.get("task_id", f"task_{uuid.uuid4().hex[:12]}"),
            goal=data.get("goal", ""),
            raw_prompt=data.get("raw_prompt", ""),
            environment=data.get("environment", []),
            constraints=constraints,
            criteria=criteria,
            max_steps=int(data.get("max_steps", 100)),
            timeout_seconds=float(data.get("timeout_seconds", 3600.0)),
            created_at=float(data.get("created_at", time.time())),
            completed_at=data.get("completed_at"),
            status=data.get("status", "active"),
        )


class IntentCompiler:
    """Compiles unstructured user instructions into a formal TaskContract."""

    @classmethod
    def compile(cls, prompt: str, target_apps: Optional[List[str]] = None) -> TaskContract:
        """Parse user prompt and extract goals, constraints, and criteria."""
        clean = (prompt or "").strip()
        tid = f"task_{uuid.uuid4().hex[:10]}"

        # Extract applications if not supplied
        apps = list(target_apps or [])
        if not apps:
            for candidate in ("Excel", "Chrome", "Firefox", "Word", "Slack", "VS Code", "Terminal", "Finder", "Explorer"):
                if candidate.lower() in clean.lower():
                    apps.append(candidate)

        # Standard safety constraints
        constraints = [
            TaskConstraint(
                name="preserve_user_credentials",
                description="Never type or exfiltrate plaintext passwords or tokens.",
                prohibited_actions=["export_secrets"],
            ),
            TaskConstraint(
                name="respect_human_control",
                description="Yield control immediately if physical mouse or keyboard moves.",
                prohibited_actions=[],
            ),
        ]

        # Extract milestones/criteria heuristically from sentences or numbered lists
        lines = [line.strip() for line in clean.splitlines() if line.strip()]
        criteria: List[CompletionCriterion] = []

        # If prompt has explicit steps (e.g. 1. ... 2. ...)
        step_lines = [l for l in lines if (len(l) > 2 and l[0].isdigit() and l[1] in (".", ")"))]
        if step_lines:
            for idx, sl in enumerate(step_lines):
                desc = sl[2:].strip()
                criteria.append(CompletionCriterion(criterion_id=f"crit_{idx+1}", description=desc))
        else:
            # Generate atomic criteria from commas / conjunctions
            criteria.append(CompletionCriterion(criterion_id="crit_1", description=f"Execute: {clean[:80]}..."))
            criteria.append(CompletionCriterion(criterion_id="crit_final", description="Verify final state matches requested outcome."))

        return TaskContract(
            task_id=tid,
            goal=lines[0] if lines else clean,
            raw_prompt=clean,
            environment=apps,
            constraints=constraints,
            criteria=criteria,
        )
