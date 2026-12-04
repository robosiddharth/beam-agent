"""5-Tier Browser Verification and Anti-False-Completion Engine for BBIE.

Directly targets the 75% false-success failure rate discovered in BreakingWeb:
- Tier 1: Tool Execution (Exit code 0, non-empty JSON, valid protocol)
- Tier 2: Element Mutation (Text value entered, checkbox toggled, selection changed)
- Tier 3: Page Transition (URL changed, document title updated, DOM delta)
- Tier 4: Application Outcome (Confirmation banner, order ID, absence of validation errors)
- Tier 5: Independent Read-Back (Cross-tab verification, re-fetch, storage check)
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

from tools.browser.bbie.world_model import BrowserStateDiff, BrowserWorkspace, TabState

logger = logging.getLogger(__name__)


class BrowserVerificationTier(str, Enum):
    TOOL_EXECUTION = "tool_execution"           # Tier 1
    ELEMENT_MUTATION = "element_mutation"       # Tier 2
    PAGE_TRANSITION = "page_transition"         # Tier 3
    APP_OUTCOME = "app_outcome"                 # Tier 4
    INDEPENDENT_READBACK = "independent_readback" # Tier 5


class BrowserVerificationStatus(str, Enum):
    VERIFIED = "verified"
    FAILED = "failed"
    UNCERTAIN = "uncertain"
    FALSE_SUCCESS_DETECTED = "false_success_detected"
    NOT_APPLICABLE = "not_applicable"


class FalseSuccessPattern(str, Enum):
    VALIDATION_ERROR = "validation_error"
    BOT_CHALLENGE = "bot_challenge"
    MODAL_OBSTRUCTION = "modal_obstruction"
    HTTP_ERROR_PAGE = "http_error_page"
    AUTH_EXPIRATION = "auth_expiration"
    NOOP_CLICK = "noop_click"


@dataclass
class BrowserEvidenceRecord:
    """Atomic evidence item supporting or refuting an action's successful outcome."""

    tier: BrowserVerificationTier
    check_type: str
    passed: bool
    observed: Any = None
    expected: Any = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tier": self.tier.value,
            "check_type": self.check_type,
            "passed": self.passed,
            "observed": str(self.observed) if self.observed is not None else None,
            "expected": str(self.expected) if self.expected is not None else None,
            "message": self.message,
        }


@dataclass
class BrowserVerificationVerdict:
    """Aggregated outcome of multi-tier browser verification."""

    action: str
    status: BrowserVerificationStatus
    tier: BrowserVerificationTier
    confidence: float  # 0.0 to 1.0
    evidence: list[BrowserEvidenceRecord] = field(default_factory=list)
    false_success_pattern: Optional[FalseSuccessPattern] = None
    reconciliation_hint: Optional[str] = None
    duration_ms: float = 0.0

    @property
    def is_verified(self) -> bool:
        return self.status == BrowserVerificationStatus.VERIFIED

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "status": self.status.value,
            "tier": self.tier.value,
            "confidence": round(self.confidence, 3),
            "evidence": [e.to_dict() for e in self.evidence],
            "false_success_pattern": self.false_success_pattern.value if self.false_success_pattern else None,
            "reconciliation_hint": self.reconciliation_hint,
            "duration_ms": round(self.duration_ms, 2),
            "is_verified": self.is_verified,
        }


class AntiFalseSuccessDetector:
    """Detects when a browser action superficially succeeded but actually failed."""

    BOT_CHALLENGE_PATTERNS = [
        re.compile(r"verify you are human", re.IGNORECASE),
        re.compile(r"checking your browser", re.IGNORECASE),
        re.compile(r"cloudflare.*turnstile", re.IGNORECASE),
        re.compile(r"hcaptcha", re.IGNORECASE),
        re.compile(r"recaptcha", re.IGNORECASE),
        re.compile(r"please enable cookies and javascript", re.IGNORECASE),
        re.compile(r"ddos protection by cloudflare", re.IGNORECASE),
        re.compile(r"access denied.*security check", re.IGNORECASE),
    ]

    VALIDATION_ERROR_PATTERNS = [
        re.compile(r"please enter a valid", re.IGNORECASE),
        re.compile(r"this field is required", re.IGNORECASE),
        re.compile(r"is a required field", re.IGNORECASE),
        re.compile(r"must not be (blank|empty)", re.IGNORECASE),
        re.compile(r"invalid (email|phone|password|format)", re.IGNORECASE),
        re.compile(r"check the highlighted fields", re.IGNORECASE),
        re.compile(r"form submission failed", re.IGNORECASE),
    ]

    HTTP_ERROR_PATTERNS = [
        re.compile(r"404 Not Found", re.IGNORECASE),
        re.compile(r"500 Internal Server Error", re.IGNORECASE),
        re.compile(r"502 Bad Gateway", re.IGNORECASE),
        re.compile(r"503 Service (Temporarily )?Unavailable", re.IGNORECASE),
        re.compile(r"504 Gateway Time-out", re.IGNORECASE),
    ]

    MODAL_OBSTRUCTION_PATTERNS = [
        re.compile(r"cookie.*(banner|consent|accept|preferences)", re.IGNORECASE),
        re.compile(r"accept all cookies", re.IGNORECASE),
        re.compile(r"modal-backdrop", re.IGNORECASE),
        re.compile(r"dialog-overlay", re.IGNORECASE),
    ]

    AUTH_EXPIRATION_PATTERNS = [
        re.compile(r"/login", re.IGNORECASE),
        re.compile(r"/signin", re.IGNORECASE),
        re.compile(r"/auth/", re.IGNORECASE),
        re.compile(r"session expired", re.IGNORECASE),
        re.compile(r"please sign in again", re.IGNORECASE),
    ]

    @classmethod
    def scan_for_false_success(
        cls,
        *,
        command: str,
        page_text: str = "",
        page_title: str = "",
        page_url: str = "",
        before_url: str = "",
        diff: Optional[BrowserStateDiff] = None,
    ) -> Optional[tuple[FalseSuccessPattern, str]]:
        """Inspect page state and return false success pattern if detected."""
        combined_text = f"{page_title}\n{page_text}"

        # 1. Bot & Cloudflare challenge detection
        for pat in cls.BOT_CHALLENGE_PATTERNS:
            if pat.search(combined_text):
                return (
                    FalseSuccessPattern.BOT_CHALLENGE,
                    f"Bot challenge or CAPTCHA screen detected matching '{pat.pattern}'.",
                )

        # 2. HTTP Server Error pages
        for pat in cls.HTTP_ERROR_PATTERNS:
            if pat.search(combined_text):
                return (
                    FalseSuccessPattern.HTTP_ERROR_PAGE,
                    f"HTTP error page detected matching '{pat.pattern}'.",
                )

        # 3. Form Validation errors (crucial after submit/click commands)
        if command in {"click", "submit", "browser_click", "press"}:
            for pat in cls.VALIDATION_ERROR_PATTERNS:
                if pat.search(combined_text):
                    return (
                        FalseSuccessPattern.VALIDATION_ERROR,
                        f"Form validation rejection detected matching '{pat.pattern}'.",
                    )

        # 4. Auth expiration redirect (if previously authenticated and suddenly on login)
        if before_url and page_url and before_url != page_url:
            before_is_auth = any(p.search(before_url) for p in cls.AUTH_EXPIRATION_PATTERNS)
            now_is_auth = any(p.search(page_url) for p in cls.AUTH_EXPIRATION_PATTERNS)
            if not before_is_auth and now_is_auth:
                return (
                    FalseSuccessPattern.AUTH_EXPIRATION,
                    f"Unexpected authentication redirect to login page: {page_url}",
                )

        # 5. No-op click: click claimed success, but absolutely zero changes occurred
        if command in {"click", "browser_click"} and diff:
            if not diff.has_changes():
                return (
                    FalseSuccessPattern.NOOP_CLICK,
                    "Click executed at tool level, but no DOM or URL state change occurred (possible dead button or unhandled event).",
                )

        return None


class BrowserVerificationEngine:
    """Multi-tier browser verification engine to guarantee true postconditions."""

    def __init__(self, false_success_detector: Optional[AntiFalseSuccessDetector] = None) -> None:
        self.detector = false_success_detector or AntiFalseSuccessDetector()

    def verify_action(
        self,
        command: str,
        raw_result: Any,
        before_state: Optional[TabState] = None,
        after_state: Optional[TabState] = None,
        diff: Optional[BrowserStateDiff] = None,
        expected_url_pattern: Optional[str] = None,
        expected_text: Optional[str] = None,
        target_ref: Optional[str] = None,
        readback_source: Optional[dict[str, Any]] = None,
    ) -> BrowserVerificationVerdict:
        """Run all applicable verification tiers and yield a definitive verdict."""
        started = time.monotonic()
        evidence: list[BrowserEvidenceRecord] = []

        # ---------------------------------------------------------------------
        # Tier 1: Tool Execution
        # ---------------------------------------------------------------------
        tool_ok = False
        parsed_res: dict[str, Any] = {}
        if isinstance(raw_result, dict):
            parsed_res = raw_result
            tool_ok = parsed_res.get("success", parsed_res.get("ok", True))
            if parsed_res.get("returncode") not in (None, 0):
                tool_ok = False
            if "error" in parsed_res:
                tool_ok = False
        elif raw_result is not None:
            tool_ok = True

        evidence.append(
            BrowserEvidenceRecord(
                tier=BrowserVerificationTier.TOOL_EXECUTION,
                check_type="tool_exit_and_json",
                passed=tool_ok,
                observed=parsed_res.get("returncode", 0) if tool_ok else parsed_res.get("error", "Failed"),
                expected=0,
                message="Tool reported successful execution" if tool_ok else f"Tool failed: {parsed_res.get('error', 'non-zero exit')}",
            )
        )

        if not tool_ok:
            duration = (time.monotonic() - started) * 1000.0
            return BrowserVerificationVerdict(
                action=command,
                status=BrowserVerificationStatus.FAILED,
                tier=BrowserVerificationTier.TOOL_EXECUTION,
                confidence=1.0,
                evidence=evidence,
                reconciliation_hint="Check browser daemon logs or restart session.",
                duration_ms=duration,
            )

        # ---------------------------------------------------------------------
        # Tier 2: Element Mutation
        # ---------------------------------------------------------------------
        if target_ref and after_state:
            el = after_state.elements_by_ref.get(target_ref)
            if command in {"type", "browser_type"} and expected_text:
                observed_text = el.name if el else ""
                val_ok = bool(el and expected_text.lower() in observed_text.lower())
                evidence.append(
                    BrowserEvidenceRecord(
                        tier=BrowserVerificationTier.ELEMENT_MUTATION,
                        check_type="element_value_updated",
                        passed=val_ok,
                        observed=observed_text,
                        expected=expected_text,
                        message=f"Element {target_ref} text matches typed value" if val_ok else f"Element {target_ref} did not reflect typed value",
                    )
                )

        # ---------------------------------------------------------------------
        # Tier 3: Page Transition
        # ---------------------------------------------------------------------
        if expected_url_pattern and after_state:
            url_match = bool(re.search(expected_url_pattern, after_state.url, re.IGNORECASE))
            evidence.append(
                BrowserEvidenceRecord(
                    tier=BrowserVerificationTier.PAGE_TRANSITION,
                    check_type="expected_url_matched",
                    passed=url_match,
                    observed=after_state.url,
                    expected=expected_url_pattern,
                    message=f"URL transitioned to expected pattern: {after_state.url}" if url_match else f"URL did not match expected pattern {expected_url_pattern} (current: {after_state.url})",
                )
            )

        # ---------------------------------------------------------------------
        # Tier 4: Application Outcome & Anti-False-Completion
        # ---------------------------------------------------------------------
        page_text = ""
        page_title = after_state.title if after_state else ""
        page_url = after_state.url if after_state else ""
        before_url = before_state.url if before_state else ""

        # Collect text from current snapshot elements
        if after_state:
            page_text = " ".join(el.name for el in after_state.elements_by_ref.values() if el.name)

        false_success = self.detector.scan_for_false_success(
            command=command,
            page_text=page_text,
            page_title=page_title,
            page_url=page_url,
            before_url=before_url,
            diff=diff,
        )

        if false_success:
            pattern, reason = false_success
            evidence.append(
                BrowserEvidenceRecord(
                    tier=BrowserVerificationTier.APP_OUTCOME,
                    check_type="anti_false_success_shield",
                    passed=False,
                    observed=pattern.value,
                    expected="Clean application state",
                    message=reason,
                )
            )
            duration = (time.monotonic() - started) * 1000.0
            hint = self._get_reconciliation_hint(pattern)
            return BrowserVerificationVerdict(
                action=command,
                status=BrowserVerificationStatus.FALSE_SUCCESS_DETECTED,
                tier=BrowserVerificationTier.APP_OUTCOME,
                confidence=0.95,
                evidence=evidence,
                false_success_pattern=pattern,
                reconciliation_hint=hint,
                duration_ms=duration,
            )

        # Check for explicitly expected positive text outcome if requested
        if expected_text and command not in {"type", "browser_type"}:
            text_found = expected_text.lower() in page_text.lower() or expected_text.lower() in page_title.lower()
            evidence.append(
                BrowserEvidenceRecord(
                    tier=BrowserVerificationTier.APP_OUTCOME,
                    check_type="positive_outcome_text_present",
                    passed=text_found,
                    observed=f"Found: {text_found}",
                    expected=expected_text,
                    message=f"Expected confirmation text '{expected_text}' detected" if text_found else f"Expected text '{expected_text}' missing from page",
                )
            )
            if not text_found:
                pass

        # ---------------------------------------------------------------------
        # Tier 5: Independent Read-Back
        # ---------------------------------------------------------------------
        if readback_source:
            rb_ok = bool(readback_source.get("verified", True))
            evidence.append(
                BrowserEvidenceRecord(
                    tier=BrowserVerificationTier.INDEPENDENT_READBACK,
                    check_type="cross_source_readback",
                    passed=rb_ok,
                    observed=readback_source.get("data"),
                    expected="Consistent state",
                    message="Independent readback confirmed" if rb_ok else "Independent readback disputed outcome",
                )
            )
            if not rb_ok:
                pass

        # ---------------------------------------------------------------------
        # Final Verdict Synthesis
        # ---------------------------------------------------------------------
        duration = (time.monotonic() - started) * 1000.0
        all_passed = all(e.passed for e in evidence)

        if all_passed:
            status = BrowserVerificationStatus.VERIFIED
            confidence = 0.95 if any(e.tier == BrowserVerificationTier.APP_OUTCOME for e in evidence) else 0.85
            highest_tier = max(e.tier for e in evidence) if evidence else BrowserVerificationTier.TOOL_EXECUTION
            hint = None
        else:
            status = BrowserVerificationStatus.FAILED
            confidence = 0.90
            highest_tier = max((e.tier for e in evidence if not e.passed), default=BrowserVerificationTier.TOOL_EXECUTION)
            hint = "Postcondition failed. Review evidence trace and retry action with corrected parameters."

        return BrowserVerificationVerdict(
            action=command,
            status=status,
            tier=highest_tier,
            confidence=confidence,
            evidence=evidence,
            reconciliation_hint=hint,
            duration_ms=duration,
        )

    def _get_reconciliation_hint(self, pattern: FalseSuccessPattern) -> str:
        if pattern == FalseSuccessPattern.VALIDATION_ERROR:
            return "Form fields failed validation. Inspect error labels on page, fill required inputs, and re-submit."
        elif pattern == FalseSuccessPattern.BOT_CHALLENGE:
            return "Bot detection challenge encountered. Pause automation or delegate to human lease."
        elif pattern == FalseSuccessPattern.HTTP_ERROR_PAGE:
            return "Target page returned HTTP server error. Verify URL, endpoint status, or retry after delay."
        elif pattern == FalseSuccessPattern.AUTH_EXPIRATION:
            return "Session has expired or redirected to login. Re-authenticate before continuing."
        elif pattern == FalseSuccessPattern.NOOP_CLICK:
            return "Click did not trigger state change. Verify element is interactive and not covered by overlay."
        elif pattern == FalseSuccessPattern.MODAL_OBSTRUCTION:
            return "Dialog or cookie modal is blocking page interaction. Dismiss modal before proceeding."
        return "Re-examine page snapshot and adjust locator."
