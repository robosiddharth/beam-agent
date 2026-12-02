"""Hierarchical Planner and Task DAG for BCIE.

Decomposes goals into a milestone dependency graph and coordinates strategic,
task, and action-level planning with adaptive replanning on failure.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set

from tools.computer_use.bcie.action_ir import BeamAction, RiskLevel
from tools.computer_use.bcie.contract import CriterionStatus, TaskContract
from tools.computer_use.bcie.skills_memory import AppProfile, ProceduralSkill, SkillRegistry
from tools.computer_use.bcie.verification import EvidenceRecord
from tools.computer_use.bcie.world_model import ComputerState

logger = logging.getLogger(__name__)


class MilestoneStatus(str, Enum):
    PENDING = "pending"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class Milestone:
    """A dependent node in the task execution graph."""

    milestone_id: str
    title: str
    description: str
    dependencies: List[str] = field(default_factory=list)
    status: MilestoneStatus = MilestoneStatus.PENDING
    evidence: List[EvidenceRecord] = field(default_factory=list)
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "milestone_id": self.milestone_id,
            "title": self.title,
            "description": self.description,
            "dependencies": self.dependencies,
            "status": self.status.value,
            "evidence": [e.to_dict() for e in self.evidence],
            "error": self.error,
        }


class TaskDAG:
    """Directed Acyclic Graph of execution milestones."""

    def __init__(self) -> None:
        self.milestones: Dict[str, Milestone] = {}

    def add_milestone(self, milestone: Milestone) -> None:
        self.milestones[milestone.milestone_id] = milestone

    def get_runnable(self) -> List[Milestone]:
        """Return all milestones whose dependencies are completely satisfied."""
        runnable: List[Milestone] = []
        for m in self.milestones.values():
            if m.status in {MilestoneStatus.PENDING, MilestoneStatus.READY}:
                # Check all dependencies
                deps_satisfied = True
                for dep_id in m.dependencies:
                    dep = self.milestones.get(dep_id)
                    if not dep or dep.status != MilestoneStatus.COMPLETED:
                        deps_satisfied = False
                        break
                if deps_satisfied:
                    m.status = MilestoneStatus.READY
                    runnable.append(m)
        return runnable

    def mark_completed(self, milestone_id: str, evidence: List[EvidenceRecord]) -> None:
        if milestone_id in self.milestones:
            m = self.milestones[milestone_id]
            m.status = MilestoneStatus.COMPLETED
            m.evidence.extend(evidence)

    def mark_failed(self, milestone_id: str, error: str) -> None:
        if milestone_id in self.milestones:
            m = self.milestones[milestone_id]
            m.status = MilestoneStatus.FAILED
            m.error = error

    def is_all_completed(self) -> bool:
        return bool(self.milestones and all(m.status == MilestoneStatus.COMPLETED for m in self.milestones.values()))

    @classmethod
    def from_contract(cls, contract: TaskContract) -> TaskDAG:
        dag = cls()
        prev_id: Optional[str] = None
        for crit in contract.criteria:
            deps = [prev_id] if prev_id else []
            m = Milestone(
                milestone_id=crit.criterion_id,
                title=crit.description[:40],
                description=crit.description,
                dependencies=deps,
                status=MilestoneStatus.READY if not deps else MilestoneStatus.PENDING,
            )
            dag.add_milestone(m)
            prev_id = crit.criterion_id
        return dag


class HierarchicalPlanner:
    """Coordinates multi-level planning and adaptive failure recovery."""

    def __init__(
        self,
        contract: TaskContract,
        skill_registry: Optional[SkillRegistry] = None,
    ) -> None:
        self.contract = contract
        self.dag = TaskDAG.from_contract(contract)
        self.skill_registry = skill_registry or SkillRegistry()
        self.replan_history: List[Dict[str, Any]] = []

    def get_current_milestone(self) -> Optional[Milestone]:
        runnable = self.dag.get_runnable()
        return runnable[0] if runnable else None

    def find_skills_for_milestone(
        self,
        milestone: Milestone,
        app: Optional[str] = None,
    ) -> List[ProceduralSkill]:
        """Query reusable procedural skills that match a milestone's description or target app."""
        return self.skill_registry.find_skills(
            app=app,
            intent_query=f"{milestone.title} {milestone.description}",
        )

    def instantiate_skill(
        self,
        skill: ProceduralSkill,
        parameters: Dict[str, Any],
        epoch: int = 0,
    ) -> List[BeamAction]:
        """Compile a matched skill into executable actions bound to the contract."""
        return skill.instantiate(parameters, task_id=self.contract.task_id, epoch=epoch)

    def handle_action_failure(
        self,
        failed_action: BeamAction,
        reason: str,
        world_state: Optional[ComputerState] = None,
    ) -> List[BeamAction]:
        """Adaptive replanning: generate an alternate route rather than blindly repeating."""
        logger.info("BCIE Planner: action %s failed: %s. Generating recovery plan.", failed_action.action_id, reason)
        self.replan_history.append({
            "action_id": failed_action.action_id,
            "operation": failed_action.operation,
            "reason": reason,
        })

        recovery_actions: List[BeamAction] = []

        # Check if the target application profile has known shortcuts or quirks
        target_app = failed_action.target.get("app") or (
            world_state.active_app.app_name if world_state and world_state.active_app else ""
        )
        profile = self.skill_registry.get_app_profile(target_app) if target_app else None

        # Strategy A: If coordinate click failed, check if application has a keymap equivalent
        if failed_action.operation == "click":
            label = (failed_action.target.get("label") or "").lower()
            # If the user was clicking "save" and the app has a save shortcut
            if profile and "save" in label and "save" in profile.keymap:
                recovery_actions.append(
                    BeamAction(
                        action_id=f"rec_shortcut_{failed_action.action_id}",
                        task_id=failed_action.task_id,
                        operation="hotkey",
                        arguments={"hotkey": profile.keymap["save"]},
                        risk_level=RiskLevel.MEDIUM,
                    )
                )
            else:
                # 1. Take an AX snapshot to locate fresh element coordinates
                recovery_actions.append(
                    BeamAction(
                        action_id=f"rec_snap_{failed_action.action_id}",
                        task_id=failed_action.task_id,
                        operation="screenshot",
                        arguments={"mode": "ax"},
                        risk_level=RiskLevel.LOW,
                    )
                )
                # 2. If target had a label, try pressing Return / Space
                recovery_actions.append(
                    BeamAction(
                        action_id=f"rec_key_{failed_action.action_id}",
                        task_id=failed_action.task_id,
                        operation="press_hotkey",
                        arguments={"key": "return"},
                        risk_level=RiskLevel.MEDIUM,
                    )
                )

        # Strategy B: If typing failed, try focusing the field first
        elif failed_action.operation == "type":
            recovery_actions.append(
                BeamAction(
                    action_id=f"rec_focus_{failed_action.action_id}",
                    task_id=failed_action.task_id,
                    operation="click",
                    target=failed_action.target,
                    risk_level=RiskLevel.MEDIUM,
                )
            )
            recovery_actions.append(failed_action)

        return recovery_actions
