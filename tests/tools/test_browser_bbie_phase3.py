"""Unit and integration tests for Phase 3 of Beam Browser Intelligence Engine (BBIE).

Covers:
- URL Normalization (stripping tracking parameters, canonicalizing URLs)
- Tab Deduplication (reusing open tabs matching URL/domain)
- 8 GB RAM Guardrails (soft cap of 3 tabs, LRU eviction of agent tabs)
- User-Owned Tab Invariant (never evicting protected user tabs)
- Memory Pruning (dropping heavy DOM snapshot element trees for background tabs)
"""

import time
import pytest

from tools.browser.bbie.world_model import (
    BrowserElementNode,
    BrowserWorkspace,
    TabRole,
    TabState,
)
from tools.browser.bbie.tab_orchestrator import (
    TabAction,
    TabOrchestrationPlan,
    TabOrchestrator,
    normalize_url,
)


# -----------------------------------------------------------------------------
# 1. URL Normalization Tests
# -----------------------------------------------------------------------------

def test_normalize_url_strips_tracking_params():
    url_with_tracking = "https://example.com/product/123?utm_source=twitter&utm_medium=social&q=laptop&ref=beam"
    normalized = normalize_url(url_with_tracking)
    assert "utm_source" not in normalized
    assert "utm_medium" not in normalized
    assert "ref" not in normalized
    assert "q=laptop" in normalized
    assert normalized.startswith("https://example.com/product/123")


def test_normalize_url_canonicalizes_slashes_and_case():
    raw = "HTTPS://STORE.Example.COM/cart/?gclid=ABC12345"
    norm = normalize_url(raw)
    assert norm == "https://store.example.com/cart"


def test_normalize_url_edge_cases():
    assert normalize_url("") == ""
    assert normalize_url("not a url") == "not a url"


# -----------------------------------------------------------------------------
# 2. Tab Matching & Deduplication Tests
# -----------------------------------------------------------------------------

def test_find_matching_tab_exact_and_normalized():
    orchestrator = TabOrchestrator()
    ws = BrowserWorkspace(session_id="s1")
    ws.add_or_update_tab("tab_1", "https://docs.python.org/3/library/os.html")

    # Exact match
    matched = orchestrator.find_matching_tab(ws, "https://docs.python.org/3/library/os.html")
    assert matched is not None
    assert matched.tab_id == "tab_1"

    # Normalized match (with tracking parameters)
    matched_tracking = orchestrator.find_matching_tab(
        ws, "https://docs.python.org/3/library/os.html?utm_campaign=dev&ref=search"
    )
    assert matched_tracking is not None
    assert matched_tracking.tab_id == "tab_1"


def test_find_matching_tab_domain_only():
    orchestrator = TabOrchestrator()
    ws = BrowserWorkspace(session_id="s1")
    ws.add_or_update_tab("tab_wiki", "https://en.wikipedia.org/wiki/Artificial_intelligence")

    # Match by domain
    matched = orchestrator.find_matching_tab(
        ws, "https://en.wikipedia.org/wiki/Machine_learning", match_domain_only=True
    )
    assert matched is not None
    assert matched.tab_id == "tab_wiki"

    # Don't match different domain
    not_matched = orchestrator.find_matching_tab(
        ws, "https://arxiv.org/abs/2608.17319", match_domain_only=True
    )
    assert not_matched is None


# -----------------------------------------------------------------------------
# 3. Navigation Planning & 8 GB RAM Guardrails
# -----------------------------------------------------------------------------

def test_plan_navigation_reuses_existing_open_tab():
    orchestrator = TabOrchestrator(max_tabs=3)
    ws = BrowserWorkspace(session_id="s1")
    ws.add_or_update_tab("tab_1", "https://github.com/trending")

    plan = orchestrator.plan_navigation(ws, "https://github.com/trending?utm_source=feed")
    assert plan.action == TabAction.REUSE_TAB
    assert plan.target_tab_id == "tab_1"
    assert "Reusing tab" in plan.reason


def test_plan_navigation_opens_new_tab_under_cap():
    orchestrator = TabOrchestrator(max_tabs=3)
    ws = BrowserWorkspace(session_id="s1")
    ws.add_or_update_tab("tab_1", "https://google.com")

    # Request new tab
    plan = orchestrator.plan_navigation(ws, "https://news.ycombinator.com", prefer_new_tab=True)
    assert plan.action == TabAction.OPEN_NEW_TAB
    assert plan.target_tab_id.startswith("tab_")
    assert plan.active_tabs_count == 2


def test_plan_navigation_evicts_lru_agent_tab_at_cap():
    orchestrator = TabOrchestrator(max_tabs=3)
    ws = BrowserWorkspace(session_id="s1")

    now = time.time()
    # Tab 1: oldest
    t1 = ws.add_or_update_tab("tab_1", "https://site-one.com")
    t1.last_active_at = now - 100

    # Tab 2: middle
    t2 = ws.add_or_update_tab("tab_2", "https://site-two.com")
    t2.last_active_at = now - 50

    # Tab 3: active/newest
    t3 = ws.add_or_update_tab("tab_3", "https://site-three.com", make_active=True)
    t3.last_active_at = now

    assert len(ws.tabs) == 3

    # Request a 4th tab
    plan = orchestrator.plan_navigation(ws, "https://site-four.com", prefer_new_tab=True)
    assert plan.action == TabAction.EVICT_AND_OPEN
    assert plan.evicted_tab_id == "tab_1"  # Oldest inactive tab evicted
    assert "soft cap (3) reached" in plan.reason.lower()


def test_plan_navigation_never_evicts_user_owned_tab():
    orchestrator = TabOrchestrator(max_tabs=3)
    ws = BrowserWorkspace(session_id="s1")

    now = time.time()
    # Tab 1: oldest BUT user-owned!
    t1 = ws.add_or_update_tab("user_tab", "https://mail.google.com", is_user_owned=True)
    t1.last_active_at = now - 200

    # Tab 2: agent-owned, next oldest
    t2 = ws.add_or_update_tab("agent_tab_old", "https://docs.python.org", is_user_owned=False)
    t2.last_active_at = now - 100

    # Tab 3: active agent tab
    t3 = ws.add_or_update_tab("agent_tab_active", "https://github.com", is_user_owned=False, make_active=True)
    t3.last_active_at = now

    plan = orchestrator.plan_navigation(ws, "https://stackoverflow.com", prefer_new_tab=True)
    assert plan.action == TabAction.EVICT_AND_OPEN
    # MUST NOT evict user_tab even though it is oldest! Must evict agent_tab_old
    assert plan.evicted_tab_id == "agent_tab_old"


def test_plan_navigation_rejects_when_all_tabs_are_user_owned():
    orchestrator = TabOrchestrator(max_tabs=2)
    ws = BrowserWorkspace(session_id="s1")

    ws.add_or_update_tab("user_1", "https://mail.google.com", is_user_owned=True)
    ws.add_or_update_tab("user_2", "https://calendar.google.com", is_user_owned=True, make_active=True)

    plan = orchestrator.plan_navigation(ws, "https://wikipedia.org", prefer_new_tab=True)
    assert plan.action == TabAction.REJECT_LIMIT
    assert plan.target_tab_id is None
    assert "all 2 tabs are protected user-owned tabs" in plan.reason


# -----------------------------------------------------------------------------
# 4. Inactive Tab Memory Pruning Tests
# -----------------------------------------------------------------------------

def test_prune_inactive_tab_memory():
    orchestrator = TabOrchestrator()
    ws = BrowserWorkspace(session_id="s1")

    # Background tab with cached elements
    t1 = ws.add_or_update_tab("tab_bg", "https://site-bg.com")
    t1.elements_by_ref["@e1"] = BrowserElementNode(ref="@e1", role="button", name="Old")

    # Active tab with cached elements
    t2 = ws.add_or_update_tab("tab_active", "https://site-active.com", make_active=True)
    t2.elements_by_ref["@e2"] = BrowserElementNode(ref="@e2", role="link", name="Active")

    pruned = orchestrator.prune_inactive_tab_memory(ws)
    assert pruned == ["tab_bg"]
    assert len(t1.elements_by_ref) == 0  # Cleared to save RAM
    assert len(t2.elements_by_ref) == 1  # Active tab element cache preserved!


def test_get_orchestration_summary():
    orchestrator = TabOrchestrator(max_tabs=3)
    ws = BrowserWorkspace(session_id="s1")
    ws.add_or_update_tab("t1", "https://example.com", make_active=True)

    summary = orchestrator.get_orchestration_summary(ws)
    assert summary["total_tabs"] == 1
    assert summary["max_tabs_cap"] == 3
    assert summary["active_tab_id"] == "t1"
    assert len(summary["tabs"]) == 1
    assert summary["tabs"][0]["domain"] == "example.com"
