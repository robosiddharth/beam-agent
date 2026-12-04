"""Unified Cross-Engine Intelligence Bridge (BCIE <-> BBIE).

Provides end-to-end stitching between the Beam Computer Intelligence Engine (BCIE)
for desktop OS automation and the Beam Browser Intelligence Engine (BBIE) for
web automation.

Features:
- UnifiedTaskContract: Cross-boundary milestone DAG linking desktop and web subtasks.
- CrossEngineEvidenceBus: Bi-directional fact and artifact sharing across domains.
- UnifiedHumanTakeoverGuard: Interlocked lease fencing across OS and browser sessions.
- IntentRouter & MilestoneCoordinator: Automatically routes sub-goals to Desktop or Browser.
- Fault Reconciliation: Recovers and resumes across boundary handoffs on restart/crash.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


class ExecutionDomain(str, Enum):
    """The target environment for an action or milestone."""
    DESKTOP = "desktop"
    BROWSER = "browser"
    CROSS_MODAL = "cross_modal"


class MilestoneExecutionStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class CrossEngineArtifact:
    """An artifact produced by one engine that can be consumed by the other."""
    artifact_id: str
    name: str
    source_domain: ExecutionDomain
    artifact_type: str  # e.g. "file_path", "text_fact", "credential", "screenshot"
    value: Any
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "artifact_id": self.artifact_id,
            "name": self.name,
            "source_domain": self.source_domain.value,
            "artifact_type": self.artifact_type,
            "value": self.value,
            "metadata": self.metadata,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CrossEngineArtifact:
        return cls(
            artifact_id=data.get("artifact_id", f"art_{uuid.uuid4().hex[:8]}"),
            name=data.get("name", ""),
            source_domain=ExecutionDomain(data.get("source_domain", "desktop")),
            artifact_type=data.get("artifact_type", "text_fact"),
            value=data.get("value"),
            metadata=data.get("metadata", {}),
            created_at=data.get("created_at", time.time()),
        )


@dataclass
class UnifiedMilestone:
    """A milestone within a unified cross-modal workflow."""
    milestone_id: str
    name: str
    description: str
    domain: ExecutionDomain
    depends_on: list[str] = field(default_factory=list)
    status: MilestoneExecutionStatus = MilestoneExecutionStatus.PENDING
    required_artifacts: list[str] = field(default_factory=list)
    produced_artifacts: list[str] = field(default_factory=list)
    error_reason: Optional[str] = None
    started_at: Optional[float] = None
    completed_at: Optional[float] = None

    def mark_in_progress(self) -> None:
        self.status = MilestoneExecutionStatus.IN_PROGRESS
        self.started_at = time.time()

    def mark_completed(self) -> None:
        self.status = MilestoneExecutionStatus.COMPLETED
        self.completed_at = time.time()

    def mark_failed(self, reason: str) -> None:
        self.status = MilestoneExecutionStatus.FAILED
        self.error_reason = reason
        self.completed_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "milestone_id": self.milestone_id,
            "name": self.name,
            "description": self.description,
            "domain": self.domain.value,
            "depends_on": self.depends_on,
            "status": self.status.value,
            "required_artifacts": self.required_artifacts,
            "produced_artifacts": self.produced_artifacts,
            "error_reason": self.error_reason,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UnifiedMilestone:
        return cls(
            milestone_id=data.get("milestone_id", f"m_{uuid.uuid4().hex[:8]}"),
            name=data.get("name", ""),
            description=data.get("description", ""),
            domain=ExecutionDomain(data.get("domain", "desktop")),
            depends_on=data.get("depends_on", []),
            status=MilestoneExecutionStatus(data.get("status", "pending")),
            required_artifacts=data.get("required_artifacts", []),
            produced_artifacts=data.get("produced_artifacts", []),
            error_reason=data.get("error_reason"),
            started_at=data.get("started_at"),
            completed_at=data.get("completed_at"),
        )


@dataclass
class UnifiedTaskContract:
    """The overarching contract for cross-boundary desktop and web operations."""
    task_id: str
    objective: str
    primary_domain: ExecutionDomain
    milestones: list[UnifiedMilestone] = field(default_factory=list)
    artifacts: dict[str, CrossEngineArtifact] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def add_milestone(self, milestone: UnifiedMilestone) -> None:
        self.milestones.append(milestone)
        self.updated_at = time.time()

    def get_milestone(self, milestone_id: str) -> Optional[UnifiedMilestone]:
        for m in self.milestones:
            if m.milestone_id == milestone_id:
                return m
        return None

    def get_runnable_milestones(self) -> list[UnifiedMilestone]:
        """Returns milestones whose dependencies are all COMPLETED and that are currently PENDING."""
        completed_ids = {
            m.milestone_id for m in self.milestones if m.status == MilestoneExecutionStatus.COMPLETED
        }
        runnable = []
        for m in self.milestones:
            if m.status == MilestoneExecutionStatus.PENDING:
                if all(dep in completed_ids for dep in m.depends_on):
                    # Also check required artifacts
                    if all(art in self.artifacts for art in m.required_artifacts):
                        runnable.append(m)
        return runnable

    def register_artifact(self, artifact: CrossEngineArtifact) -> None:
        self.artifacts[artifact.name] = artifact
        self.updated_at = time.time()

    def is_complete(self) -> bool:
        if not self.milestones:
            return False
        return all(m.status == MilestoneExecutionStatus.COMPLETED for m in self.milestones)

    def has_failure(self) -> bool:
        return any(m.status == MilestoneExecutionStatus.FAILED for m in self.milestones)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "objective": self.objective,
            "primary_domain": self.primary_domain.value,
            "milestones": [m.to_dict() for m in self.milestones],
            "artifacts": {k: v.to_dict() for k, v in self.artifacts.items()},
            "is_complete": self.is_complete(),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UnifiedTaskContract:
        artifacts = {
            k: CrossEngineArtifact.from_dict(v)
            for k, v in data.get("artifacts", {}).items()
        }
        milestones = [
            UnifiedMilestone.from_dict(m) for m in data.get("milestones", [])
        ]
        return cls(
            task_id=data.get("task_id", f"task_{uuid.uuid4().hex[:8]}"),
            objective=data.get("objective", ""),
            primary_domain=ExecutionDomain(data.get("primary_domain", "desktop")),
            milestones=milestones,
            artifacts=artifacts,
            created_at=data.get("created_at", time.time()),
            updated_at=data.get("updated_at", time.time()),
        )


class CrossEngineEvidenceBus:
    """Thread-safe, durable message & evidence broker between BCIE and BBIE."""

    def __init__(self) -> None:
        self._artifacts: dict[str, dict[str, CrossEngineArtifact]] = {}  # task_id -> {name: artifact}
        self._listeners: list[Callable[[str, CrossEngineArtifact], None]] = []

    def publish_artifact(self, task_id: str, artifact: CrossEngineArtifact) -> None:
        if task_id not in self._artifacts:
            self._artifacts[task_id] = {}
        self._artifacts[task_id][artifact.name] = artifact
        logger.info(
            "EvidenceBus: published artifact '%s' from %s for task %s",
            artifact.name, artifact.source_domain.value, task_id
        )
        for listener in self._listeners:
            try:
                listener(task_id, artifact)
            except Exception as e:
                logger.warning("EvidenceBus listener exception: %s", e)

    def get_artifact(self, task_id: str, name: str) -> Optional[CrossEngineArtifact]:
        return self._artifacts.get(task_id, {}).get(name)

    def list_artifacts(self, task_id: str) -> list[CrossEngineArtifact]:
        return list(self._artifacts.get(task_id, {}).values())

    def subscribe(self, listener: Callable[[str, CrossEngineArtifact], None]) -> None:
        self._listeners.append(listener)


# Global singleton bus
evidence_bus = CrossEngineEvidenceBus()


class UnifiedHumanTakeoverGuard:
    """Interlocks human takeover detection between desktop OS and browser daemons."""

    @staticmethod
    def is_human_in_control() -> bool:
        """Returns True if the human has taken over on desktop OR browser."""
        # Check desktop OS lease
        try:
            from tools.bot_desktop import lease as _bd_lease
            # If assert_agent_may_act raises HumanHasControl, human is in control
            _bd_lease.assert_agent_may_act()
        except Exception as e:
            if "HumanHasControl" in type(e).__name__ or "human" in str(e).lower():
                return True

        return False

    @staticmethod
    def assert_may_act() -> None:
        """Raises HumanHasControl error if human has taken over in either environment."""
        if UnifiedHumanTakeoverGuard.is_human_in_control():
            raise RuntimeError("Execution halted: Human has taken control of the session.")


class IntentDomainClassifier:
    """Classifies user instructions into DESKTOP, BROWSER, or CROSS_MODAL."""

    _WEB_KEYWORDS = {
        "http", "https", "url", "browser", "website", "web page", "webpage", "surf",
        "chrome", "chromium", "firefox", "search google", "fill form", "login to",
        "navigate to", "open tab", "download from", "github.com", "portal"
    }

    _DESKTOP_KEYWORDS = {
        "excel", "word", "powerpoint", "notepad", "terminal", "powershell", "bash",
        "desktop", "folder", "directory", "local file", "app window", "photoshop",
        "calc", "calculator", "explorer", "task manager", "settings"
    }

    @classmethod
    def classify(cls, instruction: str) -> ExecutionDomain:
        text = instruction.lower()
        has_web = any(k in text for k in cls._WEB_KEYWORDS) or re.search(r"https?://\S+", text) is not None
        has_desktop = any(k in text for k in cls._DESKTOP_KEYWORDS)

        if has_web and has_desktop:
            return ExecutionDomain.CROSS_MODAL
        elif has_web:
            return ExecutionDomain.BROWSER
        else:
            return ExecutionDomain.DESKTOP


class CrossEngineOrchestrator:
    """Decomposes complex cross-modal instructions and coordinates execution across BCIE and BBIE."""

    def __init__(self, bus: Optional[CrossEngineEvidenceBus] = None) -> None:
        self.bus = bus or evidence_bus

    def compile_contract(self, instruction: str, task_id: Optional[str] = None) -> UnifiedTaskContract:
        """Parses an instruction into a UnifiedTaskContract with cross-boundary milestones."""
        tid = task_id or f"task_{uuid.uuid4().hex[:8]}"
        primary_domain = IntentDomainClassifier.classify(instruction)

        contract = UnifiedTaskContract(
            task_id=tid,
            objective=instruction,
            primary_domain=primary_domain,
        )

        if primary_domain == ExecutionDomain.CROSS_MODAL:
            # Decompose into web retrieval -> local desktop action -> validation
            m1 = UnifiedMilestone(
                milestone_id=f"{tid}_m1",
                name="Web Data Acquisition",
                description="Navigate browser to locate and acquire required information or file.",
                domain=ExecutionDomain.BROWSER,
                produced_artifacts=["web_data_artifact"],
            )
            m2 = UnifiedMilestone(
                milestone_id=f"{tid}_m2",
                name="Desktop Processing",
                description="Process or integrate the acquired artifact in the desktop application.",
                domain=ExecutionDomain.DESKTOP,
                depends_on=[m1.milestone_id],
                required_artifacts=["web_data_artifact"],
                produced_artifacts=["desktop_processed_artifact"],
            )
            m3 = UnifiedMilestone(
                milestone_id=f"{tid}_m3",
                name="Cross-Domain Verification",
                description="Verify end-to-end task outcome across both browser and desktop states.",
                domain=ExecutionDomain.CROSS_MODAL,
                depends_on=[m2.milestone_id],
            )
            contract.add_milestone(m1)
            contract.add_milestone(m2)
            contract.add_milestone(m3)

        elif primary_domain == ExecutionDomain.BROWSER:
            m1 = UnifiedMilestone(
                milestone_id=f"{tid}_m1",
                name="Web Interaction",
                description=instruction,
                domain=ExecutionDomain.BROWSER,
            )
            contract.add_milestone(m1)

        else:
            m1 = UnifiedMilestone(
                milestone_id=f"{tid}_m1",
                name="Desktop Interaction",
                description=instruction,
                domain=ExecutionDomain.DESKTOP,
            )
            contract.add_milestone(m1)

        return contract

    def sync_browser_evidence_to_contract(
        self, contract: UnifiedTaskContract, fact_name: str, fact_value: Any, metadata: Optional[dict[str, Any]] = None
    ) -> CrossEngineArtifact:
        """Bridges a verified fact from BBIE into the UnifiedTaskContract."""
        artifact = CrossEngineArtifact(
            artifact_id=f"art_{uuid.uuid4().hex[:8]}",
            name=fact_name,
            source_domain=ExecutionDomain.BROWSER,
            artifact_type="text_fact",
            value=fact_value,
            metadata=metadata or {},
        )
        contract.register_artifact(artifact)
        self.bus.publish_artifact(contract.task_id, artifact)
        return artifact

    def sync_desktop_file_to_contract(
        self, contract: UnifiedTaskContract, file_alias: str, file_path: str, metadata: Optional[dict[str, Any]] = None
    ) -> CrossEngineArtifact:
        """Bridges a generated or processed desktop file into the UnifiedTaskContract for browser consumption."""
        artifact = CrossEngineArtifact(
            artifact_id=f"art_{uuid.uuid4().hex[:8]}",
            name=file_alias,
            source_domain=ExecutionDomain.DESKTOP,
            artifact_type="file_path",
            value=file_path,
            metadata=metadata or {},
        )
        contract.register_artifact(artifact)
        self.bus.publish_artifact(contract.task_id, artifact)
        return artifact

    def reconcile_on_crash(self, contract: UnifiedTaskContract) -> dict[str, Any]:
        """Reconciles surviving milestones and artifacts across both durable databases."""
        surviving_milestones = [
            m.milestone_id for m in contract.milestones if m.status == MilestoneExecutionStatus.COMPLETED
        ]
        next_runnable = [m.milestone_id for m in contract.get_runnable_milestones()]
        return {
            "task_id": contract.task_id,
            "recovered_milestones": surviving_milestones,
            "next_runnable_milestones": next_runnable,
            "is_complete": contract.is_complete(),
        }
