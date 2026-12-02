"""Browser World Model and Tab Registry for BBIE.

Maintains canonical state of the browser workspace across all tabs, including:
- Stable tab identities, roles, and ownership (user-owned vs agent-created).
- Snapshot generation tracking and automatic @eN reference invalidation.
- Structural diffing between page states to isolate relevant changes.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


class TabRole(str, Enum):
    PRIMARY = "primary"           # Main task workflow
    RESEARCH = "research"         # Exploratory information collection
    COMPARISON = "comparison"     # Side-by-side product or document comparison
    REFERENCE = "reference"       # Documentation or guidelines kept available
    AUTH = "auth"                 # Login or identity verification
    TEMPORARY = "temporary"       # Popups, ephemeral downloads, short-lived


@dataclass
class BrowserElementNode:
    """A semantic representation of an interactive or informational browser element."""

    ref: str                              # e.g. "@e1"
    role: str                             # e.g. "button", "link", "input", "heading"
    name: str                             # Visible text or accessible name
    selector: Optional[str] = None        # CSS selector if known
    attributes: Dict[str, Any] = field(default_factory=dict)
    bounds: Tuple[int, int, int, int] = (0, 0, 0, 0)  # x, y, w, h
    tab_id: str = "default"
    snapshot_generation: int = 1
    is_interactive: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ref": self.ref,
            "role": self.role,
            "name": self.name,
            "selector": self.selector,
            "attributes": self.attributes,
            "bounds": list(self.bounds),
            "tab_id": self.tab_id,
            "snapshot_generation": self.snapshot_generation,
            "is_interactive": self.is_interactive,
        }


@dataclass
class TabState:
    """The structured state of a single browser tab."""

    tab_id: str
    url: str
    title: str = ""
    role: TabRole = TabRole.PRIMARY
    snapshot_generation: int = 1
    is_user_owned: bool = False
    is_active: bool = False
    elements_by_ref: Dict[str, BrowserElementNode] = field(default_factory=dict)
    extracted_facts: List[Dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    last_active_at: float = field(default_factory=time.time)

    @property
    def domain(self) -> str:
        """Extract the hostname/domain from the tab URL."""
        if not self.url:
            return ""
        try:
            return urlparse(self.url).netloc.lower()
        except Exception:
            return ""

    def bump_generation(self) -> int:
        """Invalidate existing element references and increment generation."""
        self.elements_by_ref.clear()
        self.snapshot_generation += 1
        return self.snapshot_generation

    def clone(self) -> TabState:
        """Create an independent copy of this tab state."""
        return TabState(
            tab_id=self.tab_id,
            url=self.url,
            title=self.title,
            role=self.role,
            snapshot_generation=self.snapshot_generation,
            is_user_owned=self.is_user_owned,
            is_active=self.is_active,
            elements_by_ref=dict(self.elements_by_ref),
            extracted_facts=list(self.extracted_facts),
            created_at=self.created_at,
            last_active_at=self.last_active_at,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tab_id": self.tab_id,
            "url": self.url,
            "domain": self.domain,
            "title": self.title,
            "role": self.role.value,
            "snapshot_generation": self.snapshot_generation,
            "is_user_owned": self.is_user_owned,
            "is_active": self.is_active,
            "elements_count": len(self.elements_by_ref),
            "extracted_facts_count": len(self.extracted_facts),
            "created_at": self.created_at,
            "last_active_at": self.last_active_at,
        }


@dataclass
class BrowserStateDiff:
    """The delta between two consecutive browser workspace states."""

    url_changed: bool = False
    title_changed: bool = False
    active_tab_changed: bool = False
    added_refs: List[str] = field(default_factory=list)
    removed_refs: List[str] = field(default_factory=list)
    summary: str = "No structural changes"

    def has_changes(self) -> bool:
        return bool(
            self.url_changed
            or self.title_changed
            or self.active_tab_changed
            or self.added_refs
            or self.removed_refs
        )


class SnapshotRefTracker:
    """Guards @eN references against cross-tab contamination and post-navigation staleness."""

    def __init__(self) -> None:
        # Key: (session_id, tab_id) -> current valid snapshot generation
        self._valid_generations: Dict[Tuple[str, str], int] = {}

    def register_generation(self, session_id: str, tab_id: str, generation: int) -> None:
        self._valid_generations[(session_id, tab_id)] = generation

    def invalidate(self, session_id: str, tab_id: str) -> None:
        if (session_id, tab_id) in self._valid_generations:
            self._valid_generations[(session_id, tab_id)] += 1

    def is_ref_valid(
        self,
        ref: str,
        session_id: str,
        tab_id: str,
        ref_generation: int,
    ) -> Tuple[bool, str]:
        """Check if an element reference is fresh and valid for the current tab state."""
        current_gen = self._valid_generations.get((session_id, tab_id), 1)
        if ref_generation < current_gen:
            return False, f"Stale reference '{ref}': generation {ref_generation} expired (current is {current_gen}). Page navigated or re-rendered."
        return True, "Valid"


class BrowserWorkspace:
    """Manages the full multi-tab state for an agent browser session."""

    def __init__(
        self,
        session_id: str = "default",
        task_id: str = "default_task",
        backend: str = "local",
    ) -> None:
        self.session_id = session_id
        self.task_id = task_id
        self.backend = backend
        self.tabs: Dict[str, TabState] = {}
        self.active_tab_id: Optional[str] = None
        self.ref_tracker = SnapshotRefTracker()

    def get_tab(self, tab_id: str) -> Optional[TabState]:
        return self.tabs.get(tab_id)

    def get_active_tab(self) -> Optional[TabState]:
        if self.active_tab_id and self.active_tab_id in self.tabs:
            return self.tabs[self.active_tab_id]
        if self.tabs:
            # Fallback to first available tab
            return next(iter(self.tabs.values()))
        return None

    def add_or_update_tab(
        self,
        tab_id: str,
        url: str,
        title: str = "",
        role: TabRole = TabRole.PRIMARY,
        is_user_owned: bool = False,
        make_active: bool = False,
    ) -> TabState:
        """Create or update a tab's metadata."""
        now = time.time()
        tab = self.tabs.get(tab_id)

        if not tab:
            tab = TabState(
                tab_id=tab_id,
                url=url,
                title=title,
                role=role,
                is_user_owned=is_user_owned,
                created_at=now,
                last_active_at=now,
            )
            self.tabs[tab_id] = tab
        else:
            if tab.url != url:
                # Navigation occurred: invalidate element references
                tab.url = url
                tab.bump_generation()
                self.ref_tracker.invalidate(self.session_id, tab_id)
            if title:
                tab.title = title
            tab.last_active_at = now

        if make_active or not self.active_tab_id:
            self.switch_tab(tab_id)

        return tab

    def switch_tab(self, tab_id: str) -> Optional[TabState]:
        """Switch the active focused tab in the workspace."""
        if tab_id not in self.tabs:
            return None

        # Deactivate previous
        if self.active_tab_id and self.active_tab_id in self.tabs:
            self.tabs[self.active_tab_id].is_active = False

        self.active_tab_id = tab_id
        tab = self.tabs[tab_id]
        tab.is_active = True
        tab.last_active_at = time.time()
        return tab

    def close_tab(self, tab_id: str, allow_user_owned: bool = False) -> Tuple[bool, str]:
        """Safely close a tab, preventing deletion of user-owned tabs unless approved."""
        tab = self.tabs.get(tab_id)
        if not tab:
            return False, f"Tab '{tab_id}' does not exist in workspace."

        if tab.is_user_owned and not allow_user_owned:
            return False, f"Refusing to close user-owned tab '{tab_id}' ({tab.title or tab.url}) without explicit authorization."

        del self.tabs[tab_id]
        if self.active_tab_id == tab_id:
            self.active_tab_id = next(iter(self.tabs.keys())) if self.tabs else None
            if self.active_tab_id:
                self.tabs[self.active_tab_id].is_active = True

        return True, f"Tab '{tab_id}' closed."

    def register_elements_from_snapshot(
        self,
        tab_id: str,
        elements: List[Dict[str, Any]],
    ) -> int:
        """Populate parsed @eN elements from an agent-browser snapshot."""
        tab = self.tabs.get(tab_id)
        if not tab:
            return 0

        tab.elements_by_ref.clear()
        gen = tab.snapshot_generation

        for el in elements:
            ref = el.get("ref") or el.get("id") or ""
            if not ref:
                continue
            if not ref.startswith("@"):
                if ref.startswith("e"):
                    ref = f"@{ref}"
                else:
                    ref = f"@e{ref}"

            node = BrowserElementNode(
                ref=ref,
                role=el.get("role", "element"),
                name=el.get("name") or el.get("text") or "",
                selector=el.get("selector"),
                attributes=el.get("attributes", {}),
                bounds=tuple(el.get("bounds", (0, 0, 0, 0))),
                tab_id=tab_id,
                snapshot_generation=gen,
                is_interactive=el.get("interactive", True),
            )
            tab.elements_by_ref[ref] = node

        self.ref_tracker.register_generation(self.session_id, tab_id, gen)
        return len(tab.elements_by_ref)

    def diff(self, previous: Optional[BrowserWorkspace]) -> BrowserStateDiff:
        """Calculate state delta between current and previous workspace snapshots."""
        if not previous:
            cur_active = self.get_active_tab()
            return BrowserStateDiff(
                url_changed=True,
                title_changed=True,
                active_tab_changed=True,
                added_refs=list(cur_active.elements_by_ref.keys()) if cur_active else [],
                summary=f"Initial workspace state: {len(self.tabs)} tab(s) open."
            )

        cur_tab = self.get_active_tab()
        prev_tab = previous.get_active_tab()

        if not cur_tab:
            return BrowserStateDiff(summary="No active tab open.")

        if not prev_tab:
            return BrowserStateDiff(
                url_changed=True,
                summary=f"Active tab opened: {cur_tab.url}",
                added_refs=list(cur_tab.elements_by_ref.keys()),
            )

        url_changed = cur_tab.url != prev_tab.url
        title_changed = cur_tab.title != prev_tab.title
        tab_changed = self.active_tab_id != previous.active_tab_id

        cur_refs = set(cur_tab.elements_by_ref.keys())
        prev_refs = set(prev_tab.elements_by_ref.keys())

        added = sorted(list(cur_refs - prev_refs))
        removed = sorted(list(prev_refs - cur_refs))

        parts = []
        if tab_changed:
            parts.append(f"switched tab to {cur_tab.tab_id} ({cur_tab.domain})")
        if url_changed:
            parts.append(f"navigated to {cur_tab.url}")
        if title_changed:
            parts.append(f"title changed to '{cur_tab.title}'")
        if added:
            parts.append(f"+{len(added)} elements")
        if removed:
            parts.append(f"-{len(removed)} elements")

        summary = "; ".join(parts) if parts else "No structural changes."

        return BrowserStateDiff(
            url_changed=url_changed,
            title_changed=title_changed,
            active_tab_changed=tab_changed,
            added_refs=added,
            removed_refs=removed,
            summary=summary,
        )

    def clone(self) -> BrowserWorkspace:
        """Create an independent deep copy of this workspace."""
        cloned = BrowserWorkspace(
            session_id=self.session_id,
            task_id=self.task_id,
            backend=self.backend,
        )
        cloned.tabs = {tid: t.clone() for tid, t in self.tabs.items()}
        cloned.active_tab_id = self.active_tab_id
        return cloned

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "task_id": self.task_id,
            "backend": self.backend,
            "active_tab_id": self.active_tab_id,
            "tabs_count": len(self.tabs),
            "tabs": {tid: t.to_dict() for tid, t in self.tabs.items()},
        }
