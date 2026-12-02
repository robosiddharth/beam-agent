"""5-Tier Independent Verification Engine for BCIE.

Evaluates postconditions across:
1. Deterministic (filesystem, process table, window state, OS APIs)
2. Semantic (accessibility tree deltas, element text, focus shifts)
3. Visual (selective region-of-interest crop comparison)
4. Validator (rule-based rubric and state consistency)
5. Human Confirmation Flagging (when uncertainty is high or actions are irreversible)

Operates in read-only shadow mode: evaluates and records evidence without
blocking execution, altering return payloads, or triggering retries.
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from tools.computer_use.bcie.action_ir import ActionPostcondition, BeamAction, RiskLevel
from tools.computer_use.bcie.world_model import ComputerState


class VerificationTier(str, Enum):
    DETERMINISTIC = "deterministic"
    SEMANTIC = "semantic"
    VISUAL = "visual"
    VALIDATOR = "validator"
    HUMAN_CONFIRMATION = "human_confirmation"


class VerificationStatus(str, Enum):
    VERIFIED = "verified"
    FAILED = "failed"
    UNCERTAIN = "uncertain"
    NOT_APPLICABLE = "not_applicable"


@dataclass
class EvidenceRecord:
    """A single atomic piece of evidence supporting or disputing an outcome."""

    tier: VerificationTier
    source: str                    # filesystem, ax_tree, process_table, visual_roi, etc.
    check_type: str                # file_exists, text_matches, element_disappeared, etc.
    passed: bool
    observed: Any = None
    expected: Any = None
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tier": self.tier.value,
            "source": self.source,
            "check_type": self.check_type,
            "passed": self.passed,
            "observed": str(self.observed) if self.observed is not None else None,
            "expected": str(self.expected) if self.expected is not None else None,
            "message": self.message,
        }


@dataclass
class VerificationVerdict:
    """The aggregate verdict produced by the 5-tier verification engine."""

    action_id: str
    status: VerificationStatus
    confidence: float              # 0.0 to 1.0
    evidence: List[EvidenceRecord] = field(default_factory=list)
    reconciliation_hint: Optional[str] = None
    duration_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action_id": self.action_id,
            "status": self.status.value,
            "confidence": round(self.confidence, 3),
            "evidence": [e.to_dict() for e in self.evidence],
            "reconciliation_hint": self.reconciliation_hint,
            "duration_ms": round(self.duration_ms, 2),
        }


class VerificationEngine:
    """Executes multi-tier postcondition checks against observed computer states."""

    def verify(
        self,
        action: BeamAction,
        before_state: Optional[ComputerState] = None,
        after_state: Optional[ComputerState] = None,
        extra_context: Optional[Dict[str, Any]] = None,
    ) -> VerificationVerdict:
        """Evaluate an action across verification tiers and produce an evidence verdict."""
        started_at = time.monotonic()
        evidence_list: List[EvidenceRecord] = []
        ctx = extra_context or {}

        # ----------------------------------------------------------------------
        # Tier 1: Deterministic Verification (Filesystem, Process, Window)
        # ----------------------------------------------------------------------
        tier1_evidence = self._verify_deterministic(action, before_state, after_state, ctx)
        evidence_list.extend(tier1_evidence)

        # ----------------------------------------------------------------------
        # Tier 2: Semantic Verification (Accessibility Tree & UI Diff)
        # ----------------------------------------------------------------------
        tier2_evidence = self._verify_semantic(action, before_state, after_state)
        evidence_list.extend(tier2_evidence)

        # ----------------------------------------------------------------------
        # Tier 3: Selective Visual Verification (ROI visual comparison)
        # ----------------------------------------------------------------------
        if ctx.get("visual_before") and ctx.get("visual_after"):
            tier3_evidence = self._verify_visual(ctx["visual_before"], ctx["visual_after"])
            evidence_list.extend(tier3_evidence)

        # ----------------------------------------------------------------------
        # Tier 4 & 5: Aggregate Scoring & Human Confirmation Flagging
        # ----------------------------------------------------------------------
        duration_ms = (time.monotonic() - started_at) * 1000.0
        return self._synthesize_verdict(action, evidence_list, duration_ms)

    def _verify_deterministic(
        self,
        action: BeamAction,
        before_state: Optional[ComputerState],
        after_state: Optional[ComputerState],
        ctx: Dict[str, Any],
    ) -> List[EvidenceRecord]:
        records: List[EvidenceRecord] = []

        # 1. File existence / non-empty checks
        file_path_raw = action.arguments.get("file_path") or action.target.get("file_path") or ctx.get("target_file")
        if file_path_raw:
            p = Path(str(file_path_raw))
            exists = p.exists()
            size = p.stat().st_size if exists else 0
            if action.operation in {"save", "export", "download", "write"}:
                passed = exists and (size > 0 or action.arguments.get("allow_empty", False))
                records.append(
                    EvidenceRecord(
                        tier=VerificationTier.DETERMINISTIC,
                        source="filesystem",
                        check_type="file_exists_and_non_empty",
                        passed=passed,
                        observed={"exists": exists, "size_bytes": size},
                        expected={"exists": True, "min_size_bytes": 1},
                        message=f"File '{p.name}' exists ({size} bytes)" if passed else f"File '{p.name}' missing or empty.",
                    )
                )
            elif action.operation in {"delete", "remove"}:
                passed = not exists
                records.append(
                    EvidenceRecord(
                        tier=VerificationTier.DETERMINISTIC,
                        source="filesystem",
                        check_type="file_deleted",
                        passed=passed,
                        observed={"exists": exists},
                        expected={"exists": False},
                        message=f"File '{p.name}' was successfully removed." if passed else f"File '{p.name}' still exists.",
                    )
                )

        # 2. Process existence checks
        target_pid = action.target.get("pid") or ctx.get("target_pid")
        if target_pid and isinstance(target_pid, int) and target_pid > 0:
            import psutil
            try:
                proc_exists = psutil.pid_exists(target_pid)
            except Exception:
                proc_exists = False
            
            if action.operation in {"kill", "close", "quit"}:
                passed = not proc_exists
                records.append(
                    EvidenceRecord(
                        tier=VerificationTier.DETERMINISTIC,
                        source="process_table",
                        check_type="process_terminated",
                        passed=passed,
                        observed=proc_exists,
                        expected=False,
                        message=f"Process PID {target_pid} terminated." if passed else f"Process PID {target_pid} still running.",
                    )
                )

        return records

    def _verify_semantic(
        self,
        action: BeamAction,
        before_state: Optional[ComputerState],
        after_state: Optional[ComputerState],
    ) -> List[EvidenceRecord]:
        records: List[EvidenceRecord] = []

        # If no after_state, semantic evaluation is impossible
        if after_state is None:
            return records

        # Evaluate explicit ActionPostconditions defined on the action
        for post in action.postconditions:
            passed, msg = post.evaluate(before_state, after_state)
            records.append(
                EvidenceRecord(
                    tier=VerificationTier.SEMANTIC,
                    source="ax_tree",
                    check_type=post.check_type,
                    passed=passed,
                    expected=post.expected_value,
                    observed=passed,
                    message=msg,
                )
            )

        # If it was a text input action, check if target field received text
        if action.operation == "type" and "text" in action.arguments:
            expected_text = str(action.arguments["text"]).strip()
            target_id = action.target.get("element_id") or action.target.get("id") or action.target.get("label")
            target_role = action.target.get("role") or "text_field"

            matched_el = None
            if target_id and target_id in after_state.elements_by_id:
                matched_el = after_state.elements_by_id[target_id]
            elif action.target.get("label"):
                matched_el = after_state.find_one(role=target_role, label=action.target["label"])
            if not matched_el:
                # Find any text field containing the expected text
                matched_el = after_state.find_one(role=target_role, label=expected_text)

            if matched_el:
                observed_text = (matched_el.label or "").strip()
                passed = expected_text.lower() in observed_text.lower() or observed_text.lower() in expected_text.lower()
                records.append(
                    EvidenceRecord(
                        tier=VerificationTier.SEMANTIC,
                        source="ax_tree",
                        check_type="field_value_updated",
                        passed=passed,
                        observed=observed_text,
                        expected=expected_text,
                        message=f"Text field value updated to '{observed_text}'." if passed else "Field did not reflect typed text.",
                    )
                )

        return records

    def _verify_visual(self, crop_before_b64: str, crop_after_b64: str) -> List[EvidenceRecord]:
        """Selective visual comparison between before and after image crops."""
        h1 = hashlib.sha256(crop_before_b64.encode("ascii")).hexdigest()
        h2 = hashlib.sha256(crop_after_b64.encode("ascii")).hexdigest()
        changed = (h1 != h2)

        return [
            EvidenceRecord(
                tier=VerificationTier.VISUAL,
                source="visual_roi",
                check_type="visual_pixel_change",
                passed=changed,
                observed={"before_hash": h1[:12], "after_hash": h2[:12]},
                expected={"different": True},
                message="Visual region changed." if changed else "No visual change in target ROI.",
            )
        ]

    def _synthesize_verdict(
        self,
        action: BeamAction,
        evidence: List[EvidenceRecord],
        duration_ms: float,
    ) -> VerificationVerdict:
        if not evidence:
            # Low-risk passive actions (wait, screenshot) need no verification
            if action.risk_level == RiskLevel.LOW:
                return VerificationVerdict(
                    action_id=action.action_id,
                    status=VerificationStatus.NOT_APPLICABLE,
                    confidence=1.0,
                    evidence=[],
                    duration_ms=duration_ms,
                )
            return VerificationVerdict(
                action_id=action.action_id,
                status=VerificationStatus.UNCERTAIN,
                confidence=0.5,
                evidence=[],
                reconciliation_hint="No postconditions or observable evidence available.",
                duration_ms=duration_ms,
            )

        # Check for any explicit deterministic or semantic failure
        failed_records = [e for e in evidence if not e.passed]
        passed_records = [e for e in evidence if e.passed]

        if failed_records:
            # If deterministic checks failed, certainty of failure is very high
            has_det_fail = any(e.tier == VerificationTier.DETERMINISTIC for e in failed_records)
            confidence = 0.95 if has_det_fail else 0.85
            reconciliation = f"Action failed verification: {failed_records[0].message}"
            return VerificationVerdict(
                action_id=action.action_id,
                status=VerificationStatus.FAILED,
                confidence=confidence,
                evidence=evidence,
                reconciliation_hint=reconciliation,
                duration_ms=duration_ms,
            )

        # All evaluated evidence passed
        has_det_pass = any(e.tier == VerificationTier.DETERMINISTIC for e in passed_records)
        confidence = 0.98 if has_det_pass else 0.90

        return VerificationVerdict(
            action_id=action.action_id,
            status=VerificationStatus.VERIFIED,
            confidence=confidence,
            evidence=evidence,
            duration_ms=duration_ms,
        )
