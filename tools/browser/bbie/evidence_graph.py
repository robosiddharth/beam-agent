"""Browser Evidence Graph and Stop Conditions Engine for BBIE.

Correlates extracted facts with source URLs, tabs, and timestamps across multi-tab browsing:
- BrowserFact: Atomic fact record with URL provenance, tab attribution, and confidence.
- Conflict Detection: Identifies contradictions across multiple websites or re-scrapes.
- Stop Condition Engine: Evaluates goal completeness against required information fields
  to prevent endless browsing loops and premature task declarations.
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


@dataclass
class BrowserFact:
    """An atomic verified piece of information extracted from a webpage."""

    subject: str
    predicate: str
    object_val: Any
    source_url: str
    tab_id: str = "tab_1"
    element_ref: Optional[str] = None
    confidence: float = 1.0
    extracted_at: float = field(default_factory=time.time)
    fact_id: str = field(default_factory=lambda: f"bf_{uuid.uuid4().hex[:8]}")

    @property
    def source_domain(self) -> str:
        try:
            return urlparse(self.source_url).netloc.lower()
        except Exception:
            return ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "fact_id": self.fact_id,
            "subject": self.subject,
            "predicate": self.predicate,
            "object_val": self.object_val,
            "source_url": self.source_url,
            "source_domain": self.source_domain,
            "tab_id": self.tab_id,
            "element_ref": self.element_ref,
            "confidence": round(self.confidence, 3),
            "extracted_at": self.extracted_at,
        }


@dataclass
class FactConflict:
    """Represents contradictory information discovered across sources."""

    subject: str
    predicate: str
    existing_fact: BrowserFact
    conflicting_fact: BrowserFact
    detected_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject": self.subject,
            "predicate": self.predicate,
            "existing": self.existing_fact.to_dict(),
            "conflicting": self.conflicting_fact.to_dict(),
            "detected_at": self.detected_at,
        }


@dataclass
class StopCondition:
    """Information requirements that determine when research/browsing is complete."""

    required_fields: set[str] = field(default_factory=set)  # e.g. {"price", "availability", "shipping"}
    min_distinct_sources: int = 1                           # minimum distinct domains required
    max_search_depth: int = 10                              # safety limit on actions
    allow_conflicts: bool = False                           # must conflicts be resolved before stop?

    def is_satisfied(self, graph: BrowserEvidenceGraph) -> tuple[bool, str, dict[str, Any]]:
        """Evaluate if the accumulated evidence satisfies the stop criteria."""
        facts = graph.get_all_facts()
        covered_fields = {f.subject.lower() for f in facts} | {f.predicate.lower() for f in facts}
        distinct_domains = {f.source_domain for f in facts if f.source_domain}

        missing_fields = {req.lower() for req in self.required_fields} - covered_fields

        stats = {
            "covered_fields": list(covered_fields),
            "missing_fields": list(missing_fields),
            "distinct_sources": len(distinct_domains),
            "required_sources": self.min_distinct_sources,
            "unresolved_conflicts": len(graph.conflicts),
        }

        # 1. Missing required information
        if missing_fields:
            return (
                False,
                f"Missing required information fields: {', '.join(sorted(missing_fields))}.",
                stats,
            )

        # 2. Source diversity check
        if len(distinct_domains) < self.min_distinct_sources:
            return (
                False,
                f"Need evidence from at least {self.min_distinct_sources} distinct sources (currently {len(distinct_domains)}).",
                stats,
            )

        # 3. Unresolved contradictions check
        if not self.allow_conflicts and graph.conflicts:
            return (
                False,
                f"There are {len(graph.conflicts)} unresolved fact conflicts. Resolve discrepancies before stopping.",
                stats,
            )

        return True, "Stop conditions fully satisfied. Sufficient evidence gathered.", stats


class BrowserEvidenceGraph:
    """A provenance-tracked graph of verified facts extracted during browsing."""

    def __init__(self, task_id: str = "default_task") -> None:
        self.task_id = task_id
        # Key: (subject.lower(), predicate.lower()) -> List of BrowserFact
        self._facts: dict[tuple[str, str], list[BrowserFact]] = {}
        self.conflicts: list[FactConflict] = []

    def add_fact(
        self,
        subject: str,
        predicate: str,
        object_val: Any,
        source_url: str,
        tab_id: str = "tab_1",
        element_ref: Optional[str] = None,
        confidence: float = 1.0,
    ) -> tuple[BrowserFact, Optional[FactConflict]]:
        """Add a fact to the evidence graph and check for contradictions."""
        key = (subject.strip().lower(), predicate.strip().lower())
        new_fact = BrowserFact(
            subject=subject.strip(),
            predicate=predicate.strip(),
            object_val=object_val,
            source_url=source_url,
            tab_id=tab_id,
            element_ref=element_ref,
            confidence=confidence,
        )

        conflict: Optional[FactConflict] = None
        if key in self._facts:
            existing_list = self._facts[key]
            # Check if any existing fact has a contradictory value
            for ex in existing_list:
                if str(ex.object_val).strip().lower() != str(object_val).strip().lower():
                    conflict = FactConflict(
                        subject=subject,
                        predicate=predicate,
                        existing_fact=ex,
                        conflicting_fact=new_fact,
                    )
                    self.conflicts.append(conflict)
                    logger.warning(
                        "BrowserEvidenceGraph: Conflict detected for (%s, %s): '%s' vs '%s'",
                        subject, predicate, ex.object_val, object_val
                    )
                    break

            existing_list.append(new_fact)
        else:
            self._facts[key] = [new_fact]

        return new_fact, conflict

    def get_facts_for_subject(self, subject: str) -> list[BrowserFact]:
        """Retrieve all facts where the subject matches."""
        target = subject.strip().lower()
        results: list[BrowserFact] = []
        for (subj, _), facts in self._facts.items():
            if subj == target:
                results.extend(facts)
        return results

    def get_all_facts(self) -> list[BrowserFact]:
        """Retrieve all facts currently stored in the graph."""
        all_facts: list[BrowserFact] = []
        for facts in self._facts.values():
            all_facts.extend(facts)
        return all_facts

    def resolve_conflict(
        self,
        conflict: FactConflict,
        strategy: str = "latest",
        preferred_domain: Optional[str] = None,
    ) -> BrowserFact:
        """Resolve a contradiction using a chosen arbitration policy.
        
        Strategies:
        - 'latest': Keep the fact with the most recent extraction timestamp.
        - 'highest_confidence': Keep the fact with higher confidence score.
        - 'authoritative_domain': Prefer a designated domain (e.g. manufacturer over reseller).
        """
        key = (conflict.subject.strip().lower(), conflict.predicate.strip().lower())

        winner = conflict.existing_fact
        loser = conflict.conflicting_fact

        if strategy == "latest":
            if conflict.conflicting_fact.extracted_at > conflict.existing_fact.extracted_at:
                winner = conflict.conflicting_fact
                loser = conflict.existing_fact
        elif strategy == "highest_confidence":
            if conflict.conflicting_fact.confidence > conflict.existing_fact.confidence:
                winner = conflict.conflicting_fact
                loser = conflict.existing_fact
        elif strategy == "authoritative_domain" and preferred_domain:
            if preferred_domain.lower() in conflict.conflicting_fact.source_domain:
                winner = conflict.conflicting_fact
                loser = conflict.existing_fact

        # Remove loser and remove from conflicts list
        if key in self._facts:
            self._facts[key] = [f for f in self._facts[key] if f.fact_id != loser.fact_id]

        self.conflicts = [c for c in self.conflicts if c != conflict]
        return winner

    def to_markdown_table(self) -> str:
        """Render all verified facts as a Markdown table for model consumption."""
        facts = self.get_all_facts()
        if not facts:
            return "No verified facts recorded."

        lines = [
            "| Subject | Property | Value | Source Domain | Confidence |",
            "| :--- | :--- | :--- | :--- | :---: |",
        ]
        for f in facts:
            domain = f.source_domain or "local"
            lines.append(f"| {f.subject} | {f.predicate} | {f.object_val} | {domain} | {f.confidence:.2f} |")

        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "facts_count": len(self.get_all_facts()),
            "conflicts_count": len(self.conflicts),
            "facts": [f.to_dict() for f in self.get_all_facts()],
            "conflicts": [c.to_dict() for c in self.conflicts],
        }
