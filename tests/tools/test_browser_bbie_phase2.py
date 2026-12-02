"""Unit and integration tests for Phase 2 of Beam Browser Intelligence Engine (BBIE).

Covers:
- 5-Tier Verification Engine (Tool Exec -> Element Mutation -> Page Transition -> App Outcome -> Independent Read-Back)
- Anti-False-Success Detector (BreakingWeb 75% failure mode prevention: Validation errors, CAPTCHAs, HTTP errors, Dead clicks)
- BrowserEvidenceRecord and BrowserVerificationVerdict models
"""

import pytest

from tools.browser.bbie.world_model import (
    BrowserElementNode,
    BrowserStateDiff,
    TabRole,
    TabState,
)
from tools.browser.bbie.verification import (
    AntiFalseSuccessDetector,
    BrowserEvidenceRecord,
    BrowserVerificationEngine,
    BrowserVerificationStatus,
    BrowserVerificationTier,
    BrowserVerificationVerdict,
    FalseSuccessPattern,
)


# -----------------------------------------------------------------------------
# 1. Models & Serialization Tests
# -----------------------------------------------------------------------------

def test_evidence_record_to_dict():
    record = BrowserEvidenceRecord(
        tier=BrowserVerificationTier.PAGE_TRANSITION,
        check_type="url_redirect",
        passed=True,
        observed="https://example.com/checkout",
        expected="https://example.com/checkout",
        message="URL successfully redirected",
    )
    d = record.to_dict()
    assert d["tier"] == "page_transition"
    assert d["check_type"] == "url_redirect"
    assert d["passed"] is True
    assert d["observed"] == "https://example.com/checkout"
    assert d["message"] == "URL successfully redirected"


def test_verification_verdict_properties_and_to_dict():
    verdict = BrowserVerificationVerdict(
        action="submit",
        status=BrowserVerificationStatus.VERIFIED,
        tier=BrowserVerificationTier.APP_OUTCOME,
        confidence=0.95,
        evidence=[
            BrowserEvidenceRecord(
                tier=BrowserVerificationTier.APP_OUTCOME,
                check_type="confirmation_text",
                passed=True,
                message="Order placed successfully",
            )
        ],
        reconciliation_hint=None,
        duration_ms=12.5,
    )
    assert verdict.is_verified is True
    d = verdict.to_dict()
    assert d["action"] == "submit"
    assert d["status"] == "verified"
    assert d["tier"] == "app_outcome"
    assert d["confidence"] == 0.95
    assert len(d["evidence"]) == 1
    assert d["is_verified"] is True


# -----------------------------------------------------------------------------
# 2. Anti-False-Success Detector Tests
# -----------------------------------------------------------------------------

def test_detector_identifies_bot_challenges():
    pattern, reason = AntiFalseSuccessDetector.scan_for_false_success(
        command="open",
        page_text="Please solve the captcha to proceed. Cloudflare Turnstile verification.",
        page_title="Just a moment...",
    )
    assert pattern == FalseSuccessPattern.BOT_CHALLENGE
    assert "Bot challenge" in reason


def test_detector_identifies_form_validation_errors():
    pattern, reason = AntiFalseSuccessDetector.scan_for_false_success(
        command="click",
        page_text="Error: This field is required. Please enter a valid email address.",
        page_title="Register Account",
    )
    assert pattern == FalseSuccessPattern.VALIDATION_ERROR
    assert "validation rejection" in reason


def test_detector_identifies_http_errors():
    pattern, reason = AntiFalseSuccessDetector.scan_for_false_success(
        command="open",
        page_text="The requested resource could not be found.",
        page_title="404 Not Found",
    )
    assert pattern == FalseSuccessPattern.HTTP_ERROR_PAGE
    assert "HTTP error" in reason


def test_detector_identifies_auth_expiration_redirect():
    pattern, reason = AntiFalseSuccessDetector.scan_for_false_success(
        command="click",
        before_url="https://app.example.com/dashboard/settings",
        page_url="https://app.example.com/login?expired=1",
        page_title="Sign In",
    )
    assert pattern == FalseSuccessPattern.AUTH_EXPIRATION
    assert "authentication redirect" in reason


def test_detector_identifies_noop_click():
    empty_diff = BrowserStateDiff()
    assert empty_diff.has_changes() is False

    pattern, reason = AntiFalseSuccessDetector.scan_for_false_success(
        command="click",
        diff=empty_diff,
        page_title="My Page",
        page_text="Static page content",
    )
    assert pattern == FalseSuccessPattern.NOOP_CLICK
    assert "no DOM or URL state change occurred" in reason


def test_detector_passes_clean_state():
    active_diff = BrowserStateDiff(url_changed=True, added_refs=["@e5"])
    res = AntiFalseSuccessDetector.scan_for_false_success(
        command="click",
        diff=active_diff,
        page_title="Welcome Dashboard",
        page_text="Your account setup is complete.",
    )
    assert res is None


# -----------------------------------------------------------------------------
# 3. BrowserVerificationEngine Multi-Tier Tests
# -----------------------------------------------------------------------------

def test_verification_tier_1_tool_failure():
    engine = BrowserVerificationEngine()
    result = {"success": False, "returncode": 1, "error": "Element @e99 not found"}

    verdict = engine.verify_action(
        command="click",
        raw_result=result,
    )
    assert verdict.is_verified is False
    assert verdict.status == BrowserVerificationStatus.FAILED
    assert verdict.tier == BrowserVerificationTier.TOOL_EXECUTION
    assert "restart session" in verdict.reconciliation_hint.lower() or "daemon" in verdict.reconciliation_hint.lower()


def test_verification_tier_2_element_mutation():
    engine = BrowserVerificationEngine()
    after_tab = TabState(tab_id="tab_1", url="https://example.com/search")
    after_tab.elements_by_ref["@e1"] = BrowserElementNode(
        ref="@e1",
        role="input",
        name="Quantum Computing Research",
    )

    verdict = engine.verify_action(
        command="type",
        raw_result={"success": True},
        after_state=after_tab,
        target_ref="@e1",
        expected_text="Quantum Computing",
    )
    assert verdict.is_verified is True
    assert verdict.status == BrowserVerificationStatus.VERIFIED
    mutation_ev = next(e for e in verdict.evidence if e.tier == BrowserVerificationTier.ELEMENT_MUTATION)
    assert mutation_ev.passed is True


def test_verification_tier_3_page_transition():
    engine = BrowserVerificationEngine()
    after_tab = TabState(tab_id="t1", url="https://store.example.com/cart/success?order_id=9871")

    # Correct URL regex pattern
    verdict = engine.verify_action(
        command="click",
        raw_result={"success": True},
        after_state=after_tab,
        expected_url_pattern=r"/cart/success\?order_id=\d+",
    )
    assert verdict.is_verified is True
    assert any(e.tier == BrowserVerificationTier.PAGE_TRANSITION and e.passed for e in verdict.evidence)

    # Failed URL pattern
    fail_verdict = engine.verify_action(
        command="click",
        raw_result={"success": True},
        after_state=after_tab,
        expected_url_pattern=r"/admin/settings",
    )
    assert fail_verdict.is_verified is False
    assert fail_verdict.status == BrowserVerificationStatus.FAILED


def test_verification_tier_4_anti_false_success_override():
    """Critical BreakingWeb defense: Tool returned ok, but page displayed validation failure."""
    engine = BrowserVerificationEngine()
    after_tab = TabState(tab_id="t1", url="https://example.com/signup", title="Sign Up")
    after_tab.elements_by_ref["@e1"] = BrowserElementNode(
        ref="@e1",
        role="alert",
        name="Please enter a valid phone number",
    )

    verdict = engine.verify_action(
        command="click",
        raw_result={"success": True}, # Superficial tool success!
        after_state=after_tab,
        diff=BrowserStateDiff(added_refs=["@e1"]),
    )
    assert verdict.is_verified is False
    assert verdict.status == BrowserVerificationStatus.FALSE_SUCCESS_DETECTED
    assert verdict.false_success_pattern == FalseSuccessPattern.VALIDATION_ERROR
    assert "Form fields failed validation" in verdict.reconciliation_hint


def test_verification_tier_5_independent_readback():
    engine = BrowserVerificationEngine()
    after_tab = TabState(tab_id="t1", url="https://example.com/dashboard", title="Dashboard")

    # Positive independent readback
    verdict_ok = engine.verify_action(
        command="click",
        raw_result={"success": True},
        after_state=after_tab,
        diff=BrowserStateDiff(url_changed=True),
        readback_source={"verified": True, "data": {"session_active": True}},
    )
    assert verdict_ok.is_verified is True
    assert any(e.tier == BrowserVerificationTier.INDEPENDENT_READBACK and e.passed for e in verdict_ok.evidence)

    # Disputed independent readback
    verdict_disputed = engine.verify_action(
        command="click",
        raw_result={"success": True},
        after_state=after_tab,
        diff=BrowserStateDiff(url_changed=True),
        readback_source={"verified": False, "data": {"session_active": False}},
    )
    assert verdict_disputed.is_verified is False
    assert verdict_disputed.status == BrowserVerificationStatus.FAILED
