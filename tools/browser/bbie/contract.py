"""Browser Task Contract and Hierarchical Task Planner for BBIE.

Compiles user instructions into immutable, verifiable task contracts with:
- Objective, allowed domains, tab limits, and purchasing policies.
- Milestone DAG decomposition for progressive navigation and extraction.
- Task status and milestone completion tracking.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


class BrowserMilestoneStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class BrowserMilestone:
    """A discrete verifiable step in a browser workflow."""

    milestone_id: str
    name: str
    description: str
    order_index: int = 0
    status: BrowserMilestoneStatus = BrowserMilestoneStatus.PENDING
    required_evidence: list[str] = field(default_factory=list)
    completed_at: Optional[float] = None

    def mark_completed(self) -> None:
        self.status = BrowserMilestoneStatus.COMPLETED
        self.completed_at = time.time()

    def mark_failed(self) -> None:
        self.status = BrowserMilestoneStatus.FAILED

    def to_dict(self) -> dict[str, Any]:
        return {
            "milestone_id": self.milestone_id,
            "name": self.name,
            "description": self.description,
            "order_index": self.order_index,
            "status": self.status.value,
            "required_evidence": self.required_evidence,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BrowserMilestone:
        return cls(
            milestone_id=data.get("milestone_id", f"m_{uuid.uuid4().hex[:6]}"),
            name=data.get("name", ""),
            description=data.get("description", ""),
            order_index=data.get("order_index", 0),
            status=BrowserMilestoneStatus(data.get("status", "pending")),
            required_evidence=data.get("required_evidence", []),
            completed_at=data.get("completed_at"),
        )


@dataclass
class BrowserTaskContract:
    """The immutable contract governing an autonomous browser task session."""

    task_id: str
    objective: str
    raw_prompt: str
    allowed_domains: list[str] = field(default_factory=list)
    max_tabs: int = 3
    allow_purchases: bool = False
    milestones: list[BrowserMilestone] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

    def is_domain_allowed(self, domain_or_url: str) -> bool:
        """Verify whether a target domain is permitted by the task contract."""
        if not self.allowed_domains:
            return True

        domain = domain_or_url.lower()
        if "://" in domain_or_url:
            try:
                domain = urlparse(domain_or_url).netloc.lower()
            except Exception:
                pass

        for allowed in self.allowed_domains:
            allowed_norm = allowed.lower().strip()
            if domain == allowed_norm or domain.endswith(f".{allowed_norm}"):
                return True
        return False

    def get_active_milestone(self) -> Optional[BrowserMilestone]:
        """Return the next pending or in-progress milestone in sequence."""
        for m in sorted(self.milestones, key=lambda x: x.order_index):
            if m.status in {BrowserMilestoneStatus.PENDING, BrowserMilestoneStatus.IN_PROGRESS}:
                return m
        return None

    def mark_milestone_completed(self, milestone_id: str) -> bool:
        """Mark a milestone as successfully completed and advance sequence."""
        for m in self.milestones:
            if m.milestone_id == milestone_id:
                m.mark_completed()
                return True
        return False

    def is_complete(self) -> bool:
        """Check if all milestones have been completed."""
        return bool(self.milestones and all(m.status == BrowserMilestoneStatus.COMPLETED for m in self.milestones))

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "objective": self.objective,
            "raw_prompt": self.raw_prompt,
            "allowed_domains": self.allowed_domains,
            "max_tabs": self.max_tabs,
            "allow_purchases": self.allow_purchases,
            "milestones": [m.to_dict() for m in self.milestones],
            "created_at": self.created_at,
            "is_complete": self.is_complete(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BrowserTaskContract:
        milestones = [BrowserMilestone.from_dict(m) for m in data.get("milestones", [])]
        return cls(
            task_id=data.get("task_id", f"task_{uuid.uuid4().hex[:8]}"),
            objective=data.get("objective", ""),
            raw_prompt=data.get("raw_prompt", ""),
            allowed_domains=data.get("allowed_domains", []),
            max_tabs=data.get("max_tabs", 3),
            allow_purchases=data.get("allow_purchases", False),
            milestones=milestones,
            created_at=data.get("created_at", time.time()),
        )


class HierarchicalBrowserPlanner:
    """Decomposes user prompts into structured BrowserTaskContracts and milestones."""

    @classmethod
    def compile_contract(
        cls,
        task_id: str,
        prompt: str,
        allowed_domains: Optional[list[str]] = None,
        max_tabs: int = 3,
        allow_purchases: bool = False,
    ) -> BrowserTaskContract:
        """Compile a user prompt into a formal BrowserTaskContract with milestones."""
        clean_prompt = prompt.strip()
        p_lower = clean_prompt.lower()

        # Determine if prompt specifies comparison, extraction, or single navigation
        is_comparison = any(w in p_lower for w in ("compare", "versus", "vs", "across"))
        is_search_and_find = any(w in p_lower for w in ("find", "search", "look up", "price of"))

        milestones: list[BrowserMilestone] = []

        if is_comparison:
            milestones = [
                BrowserMilestone(
                    milestone_id="m_src1",
                    name="Source 1 Navigation & Extraction",
                    description="Navigate to primary source and extract candidate specifications or pricing.",
                    order_index=1,
                    required_evidence=["source_1_data"],
                ),
                BrowserMilestone(
                    milestone_id="m_src2",
                    name="Source 2 Navigation & Extraction",
                    description="Navigate to comparison source and extract comparative data points.",
                    order_index=2,
                    required_evidence=["source_2_data"],
                ),
                BrowserMilestone(
                    milestone_id="m_synth",
                    name="Evidence Synthesis & Conflict Resolution",
                    description="Correlate facts in Evidence Graph and construct comparison summary.",
                    order_index=3,
                    required_evidence=["comparison_matrix"],
                ),
            ]
        elif is_search_and_find:
            milestones = [
                BrowserMilestone(
                    milestone_id="m_nav",
                    name="Navigate to Target Endpoint",
                    description="Navigate to target website and verify clean page load.",
                    order_index=1,
                ),
                BrowserMilestone(
                    milestone_id="m_locate",
                    name="Locate Target Information",
                    description="Perform search or locate target elements in DOM.",
                    order_index=2,
                ),
                BrowserMilestone(
                    milestone_id="m_extract",
                    name="Extract and Verify Fact",
                    description="Extract target fields into Evidence Graph with 5-tier verification.",
                    order_index=3,
                ),
            ]
        else:
            milestones = [
                BrowserMilestone(
                    milestone_id="m_step1",
                    name="Execute Browser Operation",
                    description="Execute requested browser workflow steps.",
                    order_index=1,
                ),
                BrowserMilestone(
                    milestone_id="m_step2",
                    name="Verify Task Completion",
                    description="Verify postcondition outcomes and application state.",
                    order_index=2,
                ),
            ]

        return BrowserTaskContract(
            task_id=task_id,
            objective=clean_prompt,
            raw_prompt=clean_prompt,
            allowed_domains=allowed_domains or [],
            max_tabs=max_tabs,
            allow_purchases=allow_purchases,
            milestones=milestones,
        )
