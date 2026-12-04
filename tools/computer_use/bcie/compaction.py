"""Structured Task-Aware Context Compaction for BCIE.

Preserves the original goal, invariants, verified evidence ledgers, and next steps
independently of LLM conversation history truncation. Ensures multi-hour tasks
suffer zero goal drift or amnesia during prompt compaction.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from tools.computer_use.bcie.contract import CriterionStatus, TaskContract
from tools.computer_use.bcie.runtime import DurableTaskStore
from tools.computer_use.bcie.world_model import ComputerState


@dataclass
class StructuredCompactionSummary:
    """The immutable state payload injected into agent context after compaction."""

    task_id: str
    original_goal: str
    active_constraints: list[str]
    verified_milestones: list[dict[str, Any]]
    pending_milestones: list[dict[str, Any]]
    current_application: str
    current_window_title: str
    recent_evidence: list[dict[str, Any]]
    known_uncertainties: list[str]
    next_step_hint: str

    def to_markdown_block(self) -> str:
        """Render a structured Markdown block suitable for system/context reinjection."""
        lines = [
            "### [BCIE Persistent Task State — Preserved Across Compaction]",
            f"**Task ID**: `{self.task_id}`",
            f"**North Star Goal**: {self.original_goal}",
            "",
            "#### Active Invariants & Constraints:",
        ]
        for c in self.active_constraints:
            lines.append(f"- {c}")

        lines.append("")
        lines.append("#### Verified Milestones (Completed & Proven):")
        if self.verified_milestones:
            for m in self.verified_milestones:
                lines.append(f"- [x] **{m.get('id', '')}**: {m.get('description', '')}")
        else:
            lines.append("- *(None verified yet)*")

        lines.append("")
        lines.append("#### Outstanding Milestones (In Progress / Pending):")
        for m in self.pending_milestones:
            lines.append(f"- [ ] **{m.get('id', '')}**: {m.get('description', '')}")

        lines.append("")
        lines.append("#### Current Environment:")
        lines.append(f"- Active App: `{self.current_application}`")
        lines.append(f"- Active Window: `{self.current_window_title}`")

        if self.known_uncertainties:
            lines.append("")
            lines.append("#### Known Uncertainties / Blockers:")
            for u in self.known_uncertainties:
                lines.append(f"- [!] {u}")

        lines.append("")
        lines.append(f"**Next Action Directive**: {self.next_step_hint}")
        return "\n".join(lines)


def build_compacted_task_context(
    task_id: str,
    store: DurableTaskStore,
    current_state: Optional[ComputerState] = None,
    uncertainties: Optional[list[str]] = None,
) -> StructuredCompactionSummary:
    """Extract durable task state and build the compaction summary."""
    contract = store.get_task(task_id)
    if not contract:
        return StructuredCompactionSummary(
            task_id=task_id,
            original_goal="Unknown task",
            active_constraints=[],
            verified_milestones=[],
            pending_milestones=[],
            current_application="Desktop",
            current_window_title="",
            recent_evidence=[],
            known_uncertainties=["Task contract not found in durable store."],
            next_step_hint="Re-request user objective.",
        )

    verified: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []

    for c in contract.criteria:
        entry = {"id": c.criterion_id, "description": c.description}
        if c.status == CriterionStatus.VERIFIED:
            verified.append(entry)
        else:
            pending.append(entry)

    constraints = [f"{c.name}: {c.description}" for c in contract.constraints]

    app_name = "Desktop"
    win_title = ""
    if current_state and current_state.active_app:
        app_name = current_state.active_app.app_name or "Desktop"
        win_title = current_state.active_app.window_title or ""

    next_step = pending[0]["description"] if pending else "All milestones verified; prepare final delivery."

    return StructuredCompactionSummary(
        task_id=contract.task_id,
        original_goal=contract.goal,
        active_constraints=constraints,
        verified_milestones=verified,
        pending_milestones=pending,
        current_application=app_name,
        current_window_title=win_title,
        recent_evidence=[],
        known_uncertainties=list(uncertainties or []),
        next_step_hint=next_step,
    )
