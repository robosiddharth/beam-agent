"""Unit and integration tests for Phase 5 of Beam Browser Intelligence Engine (BBIE).

Covers:
- Typed BrowserAction Intermediate Representation (IR)
- Preconditions and Postconditions evaluation
- Risk Classification & Sensitive Action Shield (Checkout, Payments, Passwords)
- 4-Tier Adaptive Element Resolution Ladder (@eN -> Semantic Locator -> CSS -> Visual Coordinates)
- Translation to native agent-browser CLI commands
"""

import pytest

from tools.browser.bbie.world_model import (
    BrowserElementNode,
    BrowserStateDiff,
    SnapshotRefTracker,
    TabState,
)
from tools.browser.bbie.action_ir import (
    AdaptiveActionRouter,
    BrowserAction,
    BrowserCommandType,
    BrowserPostcondition,
    BrowserPrecondition,
    BrowserRiskLevel,
)


# -----------------------------------------------------------------------------
# 1. Models & Serialization Tests
# -----------------------------------------------------------------------------

def test_browser_action_to_dict():
    action = BrowserAction(
        action_id="ba_test_1",
        task_id="task_001",
        command=BrowserCommandType.CLICK,
        tab_id="tab_1",
        target_ref="@e5",
        semantic_locator="button:Submit Order",
        css_selector="button.checkout-btn",
        coordinates=(320, 480),
        risk_level=BrowserRiskLevel.CRITICAL,
        requires_approval=True,
    )
    d = action.to_dict()
    assert d["action_id"] == "ba_test_1"
    assert d["command"] == "click"
    assert d["target_ref"] == "@e5"
    assert d["semantic_locator"] == "button:Submit Order"
    assert d["coordinates"] == [320, 480]
    assert d["risk_level"] == "critical"
    assert d["requires_approval"] is True


def test_preconditions_evaluation():
    tab = TabState(
        tab_id="tab_1",
        url="https://store.example.com/checkout",
        is_active=True,
    )
    tab.elements_by_ref["@e1"] = BrowserElementNode(
        ref="@e1", role="button", name="Place Order"
    )

    # Element exists precondition
    p_elem = BrowserPrecondition(check_type="element_exists", target={"ref": "@e1"})
    ok, msg = p_elem.evaluate(tab)
    assert ok is True

    # URL matches precondition
    p_url = BrowserPrecondition(check_type="url_matches", target={"pattern": r"/checkout$"})
    ok, msg = p_url.evaluate(tab)
    assert ok is True

    # Tab active precondition
    p_active = BrowserPrecondition(check_type="tab_active")
    ok, msg = p_active.evaluate(tab)
    assert ok is True

    # Missing element precondition
    p_missing = BrowserPrecondition(check_type="element_exists", target={"ref": "@e99"})
    ok, msg = p_missing.evaluate(tab)
    assert ok is False
    assert "not found" in msg


def test_postconditions_evaluation():
    tab = TabState(tab_id="tab_1", url="https://store.example.com/success", title="Order Confirmed")
    diff = BrowserStateDiff(url_changed=True)

    # URL changed
    post_url = BrowserPostcondition(check_type="url_changed")
    ok, _msg = post_url.evaluate(tab, diff)
    assert ok is True

    # Title contains
    post_title = BrowserPostcondition(check_type="title_contains", expected_value="Confirmed")
    ok, _msg = post_title.evaluate(tab, diff)
    assert ok is True

    # Title missing
    post_bad_title = BrowserPostcondition(check_type="title_contains", expected_value="Error Occurred")
    ok, _msg = post_bad_title.evaluate(tab, diff)
    assert ok is False


# -----------------------------------------------------------------------------
# 2. Risk Classification Tests
# -----------------------------------------------------------------------------

def test_classify_risk_critical_actions():
    # Payments / Checkout
    risk, approval = AdaptiveActionRouter.classify_risk(
        BrowserCommandType.CLICK, target_name="Place Order and Pay $99"
    )
    assert risk == BrowserRiskLevel.CRITICAL
    assert approval is True

    # Password update
    risk, approval = AdaptiveActionRouter.classify_risk(
        BrowserCommandType.CLICK, target_name="Change Password"
    )
    assert risk == BrowserRiskLevel.CRITICAL
    assert approval is True


def test_classify_risk_high_and_medium():
    # Form submission
    risk, approval = AdaptiveActionRouter.classify_risk(
        BrowserCommandType.CLICK, target_name="Submit Application Form"
    )
    assert risk == BrowserRiskLevel.HIGH
    assert approval is True

    # Typing
    risk, approval = AdaptiveActionRouter.classify_risk(
        BrowserCommandType.TYPE, target_name="Search Bar"
    )
    assert risk == BrowserRiskLevel.MEDIUM
    assert approval is False


def test_classify_risk_low():
    # Navigation and snapshot
    risk, approval = AdaptiveActionRouter.classify_risk(
        BrowserCommandType.OPEN, params={"url": "https://wikipedia.org"}
    )
    assert risk == BrowserRiskLevel.LOW
    assert approval is False

    risk, approval = AdaptiveActionRouter.classify_risk(BrowserCommandType.SNAPSHOT)
    assert risk == BrowserRiskLevel.LOW
    assert approval is False


# -----------------------------------------------------------------------------
# 3. 4-Tier Adaptive Element Resolution Ladder Tests
# -----------------------------------------------------------------------------

def test_resolve_target_priority_1_valid_ref():
    tab = TabState(tab_id="tab_1", url="https://example.com")
    tab.elements_by_ref["@e1"] = BrowserElementNode(ref="@e1", role="button", name="Search")

    action = BrowserAction(
        command=BrowserCommandType.CLICK,
        target_ref="@e1",
        semantic_locator="button:Search",
        css_selector="button#search",
    )

    target, tier = AdaptiveActionRouter.resolve_target(action, tab)
    assert target == "@e1"
    assert tier == "tier_1_ref"


def test_resolve_target_priority_2_semantic_fallback():
    """Stale or missing ref automatically heals via semantic locator fallback."""
    tab = TabState(tab_id="tab_1", url="https://example.com")
    # Tab has @e4, but action mistakenly has stale ref @e99!
    tab.elements_by_ref["@e4"] = BrowserElementNode(
        ref="@e4", role="button", name="Submit Registration Form"
    )

    action = BrowserAction(
        command=BrowserCommandType.CLICK,
        target_ref="@e99", # Stale ref!
        semantic_locator="button:Submit Registration",
        css_selector="button.submit",
    )

    target, tier = AdaptiveActionRouter.resolve_target(action, tab)
    # Must resolve to @e4 via semantic locator!
    assert target == "@e4"
    assert tier == "tier_2_semantic"


def test_resolve_target_priority_3_css_fallback():
    tab = TabState(tab_id="tab_1", url="https://example.com")

    action = BrowserAction(
        command=BrowserCommandType.CLICK,
        target_ref=None,
        semantic_locator=None,
        css_selector="div.custom-dropdown > span.caret",
    )

    target, tier = AdaptiveActionRouter.resolve_target(action, tab)
    assert target == "div.custom-dropdown > span.caret"
    assert tier == "tier_3_css"


def test_resolve_target_priority_4_coordinates_fallback():
    tab = TabState(tab_id="tab_1", url="https://example.com")

    action = BrowserAction(
        command=BrowserCommandType.CLICK,
        target_ref=None,
        semantic_locator=None,
        css_selector=None,
        coordinates=(450, 620),
    )

    target, tier = AdaptiveActionRouter.resolve_target(action, tab)
    assert target == "450,620"
    assert tier == "tier_4_coordinates"


# -----------------------------------------------------------------------------
# 4. Translation to agent-browser CLI Tests
# -----------------------------------------------------------------------------

def test_translation_to_agent_browser_cli_commands():
    # OPEN
    act_open = BrowserAction(command=BrowserCommandType.OPEN, params={"url": "https://python.org"})
    cmd, args = AdaptiveActionRouter.to_agent_browser_cli(act_open)
    assert cmd == "open"
    assert args == ["https://python.org"]

    # CLICK
    act_click = BrowserAction(command=BrowserCommandType.CLICK, target_ref="@e3")
    cmd, args = AdaptiveActionRouter.to_agent_browser_cli(act_click)
    assert cmd == "click"
    assert args == ["@e3"]

    # TYPE
    act_type = BrowserAction(command=BrowserCommandType.TYPE, target_ref="@e2", params={"text": "pytest testing"})
    cmd, args = AdaptiveActionRouter.to_agent_browser_cli(act_type)
    assert cmd == "type"
    assert args == ["@e2", "pytest testing"]

    # SCROLL
    act_scroll = BrowserAction(command=BrowserCommandType.SCROLL, params={"direction": "down", "amount": 500})
    cmd, args = AdaptiveActionRouter.to_agent_browser_cli(act_scroll)
    assert cmd == "scroll"
    assert args == ["down", "500"]

    # PRESS
    act_press = BrowserAction(command=BrowserCommandType.PRESS, params={"key": "Enter"})
    cmd, args = AdaptiveActionRouter.to_agent_browser_cli(act_press)
    assert cmd == "press"
    assert args == ["Enter"]

    # SNAPSHOT
    act_snap = BrowserAction(command=BrowserCommandType.SNAPSHOT, params={"compact": True})
    cmd, args = AdaptiveActionRouter.to_agent_browser_cli(act_snap)
    assert cmd == "snapshot"
    assert args == ["-c", "-i"]
