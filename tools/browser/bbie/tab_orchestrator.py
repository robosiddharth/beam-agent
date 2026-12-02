"""Intelligent Multi-Tab Orchestration and 8 GB RAM Guardrails for BBIE.

Optimized for an 8 GB Windows laptop:
- Tab Deduplication: Reuses existing open tabs for URLs/domains instead of opening duplicate tabs.
- Soft Tab Cap: Enforces a strict soft cap of 3 task-managed tabs per browser session.
- LRU Tab Eviction & Dormancy: Evicts or hibernates least-recently-used agent tabs when at capacity.
- User-Tab Invariant: Never evicts or closes user-owned tabs.
- Snapshot Memory Pruning: Evicts heavy DOM element trees for inactive background tabs to maintain low RAM.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from tools.browser.bbie.world_model import BrowserWorkspace, TabRole, TabState

logger = logging.getLogger(__name__)

# Strict memory guardrail constants
MAX_TASK_MANAGED_TABS = 3
TRACKING_QUERY_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "gclid", "fbclid", "ref", "source", "_ga", "_gl"
}


class TabAction(str, Enum):
    REUSE_TAB = "reuse_tab"               # Target URL already open in an existing tab
    SWITCH_TAB = "switch_tab"             # Switching focus to an existing tab
    OPEN_NEW_TAB = "open_new_tab"         # Allowed to open a new tab under the cap
    EVICT_AND_OPEN = "evict_and_open"     # At tab cap: evicted LRU tab to open new tab
    REJECT_LIMIT = "reject_limit"         # Cannot open: all tabs are protected user tabs


@dataclass
class TabOrchestrationPlan:
    """The decision plan produced by the Tab Orchestrator before any navigation."""

    action: TabAction
    target_tab_id: Optional[str]
    evicted_tab_id: Optional[str] = None
    reason: str = ""
    active_tabs_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action.value,
            "target_tab_id": self.target_tab_id,
            "evicted_tab_id": self.evicted_tab_id,
            "reason": self.reason,
            "active_tabs_count": self.active_tabs_count,
        }


def normalize_url(raw_url: str) -> str:
    """Normalize URL by stripping tracking parameters, trailing slashes, and lowercasing host."""
    if not raw_url:
        return ""
    try:
        parsed = urlparse(raw_url.strip())
        netloc = parsed.netloc.lower()
        path = parsed.path.rstrip("/")
        if not path and parsed.netloc:
            path = ""

        # Filter out tracking query params
        query_dict = parse_qs(parsed.query, keep_blank_values=False)
        cleaned_query = {k: v for k, v in query_dict.items() if k.lower() not in TRACKING_QUERY_PARAMS}
        new_query = urlencode(cleaned_query, doseq=True)

        return urlunparse((parsed.scheme.lower(), netloc, path, parsed.params, new_query, ""))
    except Exception:
        return raw_url.strip().lower()


class TabOrchestrator:
    """Coordinates tab lifecycle, deduplication, and memory guardrails."""

    def __init__(self, max_tabs: int = MAX_TASK_MANAGED_TABS) -> None:
        self.max_tabs = max_tabs

    def find_matching_tab(
        self,
        workspace: BrowserWorkspace,
        target_url: str,
        match_domain_only: bool = False,
    ) -> Optional[TabState]:
        """Find an already-open tab matching the target URL or domain."""
        norm_target = normalize_url(target_url)
        if not norm_target:
            return None

        target_domain = ""
        try:
            target_domain = urlparse(target_url).netloc.lower()
        except Exception:
            pass

        # 1. Exact or normalized URL match
        for tab in workspace.tabs.values():
            if normalize_url(tab.url) == norm_target:
                return tab

        # 2. Domain match if requested
        if match_domain_only and target_domain:
            for tab in workspace.tabs.values():
                if tab.domain == target_domain:
                    return tab

        return None

    def plan_navigation(
        self,
        workspace: BrowserWorkspace,
        target_url: str,
        role: TabRole = TabRole.PRIMARY,
        prefer_new_tab: bool = False,
    ) -> TabOrchestrationPlan:
        """Decide whether to reuse, switch, or open a new tab while enforcing the 8 GB RAM soft cap."""
        # 1. Check if target URL is already open in an existing tab
        existing = self.find_matching_tab(workspace, target_url)
        if existing:
            return TabOrchestrationPlan(
                action=TabAction.REUSE_TAB,
                target_tab_id=existing.tab_id,
                reason=f"URL '{target_url}' is already open in tab '{existing.tab_id}'. Reusing tab to prevent duplicate memory usage.",
                active_tabs_count=len(workspace.tabs),
            )

        # 2. If not opening a new tab, navigation will happen in current active tab
        if not prefer_new_tab and workspace.active_tab_id:
            active = workspace.get_active_tab()
            # If current active tab is user-owned, don't overwrite it!
            if not active or not active.is_user_owned:
                return TabOrchestrationPlan(
                    action=TabAction.REUSE_TAB,
                    target_tab_id=workspace.active_tab_id,
                    reason=f"Navigating in current active tab '{workspace.active_tab_id}'.",
                    active_tabs_count=len(workspace.tabs),
                )

        # 3. We need a new tab: check capacity against soft cap
        current_count = len(workspace.tabs)
        if current_count < self.max_tabs:
            new_id = f"tab_{current_count + 1}"
            while new_id in workspace.tabs:
                new_id = f"tab_{int(time.time() * 1000) % 100000}"

            return TabOrchestrationPlan(
                action=TabAction.OPEN_NEW_TAB,
                target_tab_id=new_id,
                reason=f"Opening new tab '{new_id}' ({current_count + 1}/{self.max_tabs} tabs in session).",
                active_tabs_count=current_count + 1,
            )

        # 4. Tab cap reached: find Least Recently Used (LRU) agent-owned tab to evict
        evict_candidate: Optional[TabState] = None
        oldest_ts = float("inf")

        for tab in workspace.tabs.values():
            if tab.is_user_owned:
                continue  # Invariant: NEVER evict user-owned tabs
            if tab.tab_id == workspace.active_tab_id:
                continue  # Invariant: don't evict the tab currently in active focus
            if tab.last_active_at < oldest_ts:
                oldest_ts = tab.last_active_at
                evict_candidate = tab

        if not evict_candidate:
            # If active tab is the only agent tab, evict it
            active = workspace.get_active_tab()
            if active and not active.is_user_owned:
                evict_candidate = active

        if evict_candidate:
            return TabOrchestrationPlan(
                action=TabAction.EVICT_AND_OPEN,
                target_tab_id=evict_candidate.tab_id,
                evicted_tab_id=evict_candidate.tab_id,
                reason=f"Tab soft cap ({self.max_tabs}) reached. Evicting LRU tab '{evict_candidate.tab_id}' ({evict_candidate.domain}) for new navigation to preserve 8 GB RAM.",
                active_tabs_count=current_count,
            )

        return TabOrchestrationPlan(
            action=TabAction.REJECT_LIMIT,
            target_tab_id=None,
            reason=f"Cannot open tab: all {current_count} tabs are protected user-owned tabs and cannot be evicted.",
            active_tabs_count=current_count,
        )

    def prune_inactive_tab_memory(self, workspace: BrowserWorkspace) -> List[str]:
        """RAM Optimization: Clears parsed DOM element caches for background tabs.
        
        Preserves metadata, URL, and extracted facts, but purges in-memory @eN element nodes.
        Returns list of pruned tab IDs.
        """
        pruned_tabs: List[str] = []
        for tid, tab in workspace.tabs.items():
            if tid != workspace.active_tab_id:
                if tab.elements_by_ref:
                    tab.elements_by_ref.clear()
                    pruned_tabs.append(tid)
        return pruned_tabs

    def get_orchestration_summary(self, workspace: BrowserWorkspace) -> Dict[str, Any]:
        """Provides a memory and lifecycle summary of tabs in the workspace."""
        active_tab = workspace.get_active_tab()
        return {
            "total_tabs": len(workspace.tabs),
            "max_tabs_cap": self.max_tabs,
            "active_tab_id": workspace.active_tab_id,
            "active_tab_url": active_tab.url if active_tab else "",
            "tabs": [
                {
                    "tab_id": tab.tab_id,
                    "url": tab.url,
                    "domain": tab.domain,
                    "role": tab.role.value,
                    "is_active": tab.is_active,
                    "is_user_owned": tab.is_user_owned,
                    "elements_cached": len(tab.elements_by_ref),
                    "last_active_ago_sec": round(time.time() - tab.last_active_at, 1),
                }
                for tab in workspace.tabs.values()
            ],
        }
