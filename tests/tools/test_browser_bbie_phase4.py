"""Unit and integration tests for Phase 4 of Beam Browser Intelligence Engine (BBIE).

Covers:
- 6-Level Perception Ladder (Metadata -> Compact Interactive -> Delta -> Scoped DOM -> Structured Extract -> Visual Fallback)
- Adaptive Ladder Level Selection based on task objective
- Visual Fallback Triggers (Canvas dominance, empty DOM, unlabeled nodes)
- Boilerplate & Cookie Banner Content Distillation
- Observation Token Budget Enforcement & Truncation
- Differential Snapshot Generation (Delta Observation)
"""

import pytest

from tools.browser.bbie.world_model import (
    BrowserElementNode,
    TabRole,
    TabState,
)
from tools.browser.bbie.perception import (
    AdaptivePerceptionLadder,
    DistilledObservation,
    PerceptionLevel,
)


# -----------------------------------------------------------------------------
# 1. PerceptionLevel & Ladder Selection Tests
# -----------------------------------------------------------------------------

def test_perception_level_hierarchy():
    assert PerceptionLevel.METADATA < PerceptionLevel.COMPACT_INTERACTIVE
    assert PerceptionLevel.COMPACT_INTERACTIVE < PerceptionLevel.DELTA_SNAPSHOT
    assert PerceptionLevel.DELTA_SNAPSHOT < PerceptionLevel.SCOPED_DOM
    assert PerceptionLevel.SCOPED_DOM < PerceptionLevel.STRUCTURED_EXTRACT
    assert PerceptionLevel.STRUCTURED_EXTRACT < PerceptionLevel.VISUAL_FALLBACK


def test_select_ladder_level_adaptive_routing():
    ladder = AdaptivePerceptionLadder()
    tab = TabState(tab_id="t1", url="https://example.com")

    # Visual tasks
    assert ladder.select_ladder_level("Analyze this chart on the canvas", tab) == PerceptionLevel.VISUAL_FALLBACK
    assert ladder.select_ladder_level("Pick a seat on the flight map", tab) == PerceptionLevel.VISUAL_FALLBACK

    # Extraction tasks
    assert ladder.select_ladder_level("Extract all flight prices from the table", tab) == PerceptionLevel.STRUCTURED_EXTRACT
    assert ladder.select_ladder_level("Compare prices across products", tab) == PerceptionLevel.STRUCTURED_EXTRACT

    # Reading tasks
    assert ladder.select_ladder_level("Read documentation about async/await", tab) == PerceptionLevel.SCOPED_DOM

    # Delta verification
    assert ladder.select_ladder_level("What changed after click", tab, has_previous_snapshot=True) == PerceptionLevel.DELTA_SNAPSHOT

    # Default interactive
    assert ladder.select_ladder_level("Fill in the checkout form and click submit", tab) == PerceptionLevel.COMPACT_INTERACTIVE


# -----------------------------------------------------------------------------
# 2. Visual Fallback Heuristics Tests
# -----------------------------------------------------------------------------

def test_visual_fallback_on_sparse_or_canvas_dom():
    ladder = AdaptivePerceptionLadder()

    # Empty DOM
    needed, reason = ladder.is_visual_fallback_required([], page_text="")
    assert needed is True
    assert "DOM is empty" in reason

    # Canvas dominated page
    canvas_node = BrowserElementNode(ref="@e1", role="canvas", name="")
    needed, reason = ladder.is_visual_fallback_required([canvas_node], page_text="")
    assert needed is True
    assert "HTML5 Canvas" in reason

    # Nameless interactive elements
    unlabeled_nodes = [
        BrowserElementNode(ref=f"@e{i}", role="button", name="", is_interactive=True)
        for i in range(10)
    ]
    needed, reason = ladder.is_visual_fallback_required(unlabeled_nodes, page_text="")
    assert needed is True
    assert "lack accessible text" in reason

    # Accessible semantic DOM: no visual fallback needed!
    healthy_nodes = [
        BrowserElementNode(ref="@e1", role="button", name="Log In", is_interactive=True),
        BrowserElementNode(ref="@e2", role="input", name="Username", is_interactive=True),
    ]
    needed, reason = ladder.is_visual_fallback_required(healthy_nodes, page_text="Welcome back")
    assert needed is False
    assert "sufficient interactive" in reason


# -----------------------------------------------------------------------------
# 3. Boilerplate Filtering & Distillation Tests
# -----------------------------------------------------------------------------

def test_is_boilerplate_detection():
    ladder = AdaptivePerceptionLadder()

    # Noise elements
    assert ladder.is_boilerplate("Accept All Cookies", "button") is True
    assert ladder.is_boilerplate("Manage Cookie Preferences", "link") is True
    assert ladder.is_boilerplate("Terms of Service", "link") is True
    assert ladder.is_boilerplate("Privacy Notice and Policy", "link") is True
    assert ladder.is_boilerplate("Copyright 2026 Example Corp", "text") is True
    assert ladder.is_boilerplate("Share on Twitter", "button") is True

    # Real application elements
    assert ladder.is_boilerplate("Checkout Now", "button") is False
    assert ladder.is_boilerplate("Search Products", "input") is False
    assert ladder.is_boilerplate("Add to Cart", "button") is False


def test_distill_snapshot_filters_noise_and_respects_budget():
    ladder = AdaptivePerceptionLadder()
    tab = TabState(tab_id="tab_1", url="https://store.example.com", title="Store")

    # Add useful elements
    tab.elements_by_ref["@e1"] = BrowserElementNode(ref="@e1", role="button", name="Add to Cart")
    tab.elements_by_ref["@e2"] = BrowserElementNode(ref="@e2", role="input", name="Quantity")

    # Add noise elements
    tab.elements_by_ref["@e3"] = BrowserElementNode(ref="@e3", role="button", name="Accept All Cookies")
    tab.elements_by_ref["@e4"] = BrowserElementNode(ref="@e4", role="link", name="Privacy Policy")

    # Distill
    obs = ladder.distill_snapshot(tab, max_tokens=500)
    assert obs.elements_count == 2
    assert obs.noise_filtered_count == 2
    assert "@e1 [button] 'Add to Cart'" in obs.content
    assert "@e2 [input] 'Quantity'" in obs.content
    assert "Accept All Cookies" not in obs.content
    assert "Privacy Policy" not in obs.content
    assert obs.truncated is False


def test_distill_snapshot_truncates_large_payloads():
    ladder = AdaptivePerceptionLadder()
    tab = TabState(tab_id="tab_large", url="https://biglist.com", title="Large Page")

    # Populate 100 elements
    for i in range(1, 101):
        tab.elements_by_ref[f"@e{i}"] = BrowserElementNode(
            ref=f"@e{i}", role="link", name=f"Category Item {i} with detailed descriptive label"
        )

    # Force tight token budget of 50 tokens (~200 chars)
    obs = ladder.distill_snapshot(tab, max_tokens=50)
    assert obs.truncated is True
    assert "Remaining elements truncated" in obs.content


# -----------------------------------------------------------------------------
# 4. Delta Snapshot Tests
# -----------------------------------------------------------------------------

def test_compute_delta_observation():
    ladder = AdaptivePerceptionLadder()

    tab_before = TabState(tab_id="t1", url="https://site.com/form", title="Form Step 1")
    tab_before.elements_by_ref["@e1"] = BrowserElementNode(ref="@e1", role="input", name="Email")
    tab_before.elements_by_ref["@e2"] = BrowserElementNode(ref="@e2", role="button", name="Next")

    tab_after = TabState(tab_id="t1", url="https://site.com/form#step2", title="Form Step 2")
    # @e1 removed, @e2 kept, @e3 added
    tab_after.elements_by_ref["@e2"] = BrowserElementNode(ref="@e2", role="button", name="Next")
    tab_after.elements_by_ref["@e3"] = BrowserElementNode(ref="@e3", role="input", name="Phone Number")

    delta_obs = ladder.compute_delta_observation(tab_after, tab_before)
    assert delta_obs.level == PerceptionLevel.DELTA_SNAPSHOT
    assert "Removed Elements (1): @e1" in delta_obs.content
    assert "+ @e3 [input] 'Phone Number'" in delta_obs.content
    assert delta_obs.elements_count == 1  # 1 added element
    assert delta_obs.token_estimate < 100
