"""Adaptive Perception Ladder and Content Distillation Engine for BBIE.

Provides a 6-level progressive perception ladder:
- Level 1: Tab Metadata (URL, title, domain) - ~20 tokens
- Level 2: Compact Interactive Snapshot (buttons, inputs, links with @eN) - ~500 tokens
- Level 3: Delta Snapshot (diff of added/removed/mutated elements) - ~150 tokens
- Level 4: Scoped DOM Snapshot (targeted container, stripping header/footer) - ~800 tokens
- Level 5: Structured Extract (table rows, product cards, key-value pairs) - ~400 tokens
- Level 6: Visual Fallback (browser_vision() invoked only when DOM is sparse/canvas)

Enforces strict observation token budgets to prevent context window bloat and keep
operation extremely efficient on 8 GB systems.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, List, Optional, Set, Tuple

from tools.browser.bbie.world_model import BrowserElementNode, TabRole, TabState

logger = logging.getLogger(__name__)

# Boilerplate noise patterns to filter from snapshots
BOILERPLATE_PATTERNS = [
    re.compile(r"cookie.*(consent|preferences|banner|policy)", re.IGNORECASE),
    re.compile(r"accept.*(all|cookies)", re.IGNORECASE),
    re.compile(r"terms (of (use|service)|and conditions)", re.IGNORECASE),
    re.compile(r"privacy (policy|notice)", re.IGNORECASE),
    re.compile(r"all rights reserved", re.IGNORECASE),
    re.compile(r"copyright \d{4}", re.IGNORECASE),
    re.compile(r"skip to (main|content)", re.IGNORECASE),
    re.compile(r"share (on|to) (facebook|twitter|linkedin|reddit)", re.IGNORECASE),
    re.compile(r"newsletter (sign\s?up|subscription)", re.IGNORECASE),
    re.compile(r"manage preferences", re.IGNORECASE),
]


class PerceptionLevel(IntEnum):
    METADATA = 1
    COMPACT_INTERACTIVE = 2
    DELTA_SNAPSHOT = 3
    SCOPED_DOM = 4
    STRUCTURED_EXTRACT = 5
    VISUAL_FALLBACK = 6


@dataclass
class DistilledObservation:
    """A token-budgeted, noise-pruned representation of webpage state."""

    level: PerceptionLevel
    tab_id: str
    url: str
    title: str
    content: str
    elements_count: int
    token_estimate: int
    noise_filtered_count: int = 0
    truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level.value,
            "level_name": self.level.name,
            "tab_id": self.tab_id,
            "url": self.url,
            "title": self.title,
            "content": self.content,
            "elements_count": self.elements_count,
            "token_estimate": self.token_estimate,
            "noise_filtered_count": self.noise_filtered_count,
            "truncated": self.truncated,
        }


class AdaptivePerceptionLadder:
    """Manages the perception tier selection and snapshot distillation."""

    def __init__(self, default_token_budget: int = 1500) -> None:
        self.default_token_budget = default_token_budget

    def select_ladder_level(
        self,
        task_objective: str,
        tab_state: TabState,
        has_previous_snapshot: bool = False,
    ) -> PerceptionLevel:
        """Dynamically select the lowest sufficient perception tier based on task and page state."""
        obj_lower = task_objective.lower()

        # Visual fallback indicators: canvas, graphs, maps, CAD, games
        if any(w in obj_lower for w in ("canvas", "chart", "graph", "map", "diagram", "draw", "plot", "seat")):
            return PerceptionLevel.VISUAL_FALLBACK

        # Data extraction indicators: table, prices, list, catalog
        if any(w in obj_lower for w in ("extract", "scrape", "prices", "table", "compare", "list items")):
            return PerceptionLevel.STRUCTURED_EXTRACT

        # Targeted reading / reading content
        if any(w in obj_lower for w in ("read article", "documentation", "readme", "read text")):
            return PerceptionLevel.SCOPED_DOM

        # Post-action verification or delta checking
        if has_previous_snapshot and any(w in obj_lower for w in ("what changed", "after click", "verify change", "delta")):
            return PerceptionLevel.DELTA_SNAPSHOT

        # Default for interaction (form filling, clicking, navigating)
        return PerceptionLevel.COMPACT_INTERACTIVE

    def is_visual_fallback_required(
        self,
        elements: list[BrowserElementNode],
        page_text: str = "",
    ) -> tuple[bool, str]:
        """Check if DOM is too sparse, canvas-based, or inaccessible, requiring visual perception."""
        # 1. Virtually empty DOM
        if len(elements) == 0 and len(page_text.strip()) < 50:
            return True, "DOM is empty or unpopulated (SPA client hydration delay or blank canvas)."

        # 2. Canvas-dominated page
        canvas_elements = [e for e in elements if e.role.lower() == "canvas"]
        if canvas_elements and len(elements) < 5:
            return True, "Page is dominated by HTML5 Canvas with no accessible child nodes."

        # 3. Elements lack names or roles
        interactive = [e for e in elements if e.is_interactive]
        if interactive:
            nameless_count = sum(1 for e in interactive if not e.name.strip())
            if nameless_count / len(interactive) > 0.8:
                return True, f"{nameless_count}/{len(interactive)} interactive elements lack accessible text or labels."

        return False, "DOM provides sufficient interactive and accessible semantic nodes."

    def is_boilerplate(self, name: str, role: str) -> bool:
        """Check if an element is boilerplate noise (cookies, legal, share buttons)."""
        if not name:
            return False
        for pat in BOILERPLATE_PATTERNS:
            if pat.search(name):
                return True
        return False

    def distill_snapshot(
        self,
        tab: TabState,
        max_tokens: Optional[int] = None,
        only_interactive: bool = True,
    ) -> DistilledObservation:
        """Distill elements into a concise, noise-filtered, budget-respecting representation."""
        budget = max_tokens or self.default_token_budget
        max_chars = budget * 4

        lines: list[str] = [f"=== Tab {tab.tab_id}: {tab.title} ({tab.url}) ==="]
        filtered_noise = 0
        accepted_nodes: list[BrowserElementNode] = []

        # Sort elements by ref order
        sorted_elements = sorted(
            tab.elements_by_ref.values(),
            key=lambda e: int(e.ref.replace("@e", "")) if e.ref.replace("@e", "").isdigit() else 0,
        )

        for el in sorted_elements:
            if only_interactive and not el.is_interactive:
                continue

            # Filter boilerplate noise
            if self.is_boilerplate(el.name, el.role):
                filtered_noise += 1
                continue

            # Format concise element line
            role_desc = el.role
            name_desc = f" '{el.name}'" if el.name else ""
            line = f"{el.ref} [{role_desc}]{name_desc}"
            lines.append(line)
            accepted_nodes.append(el)

        content = "\n".join(lines)
        truncated = False

        if len(content) > max_chars:
            # Enforce budget: truncate safely, adding truncation notice
            content = content[:max_chars - 60] + "\n... [Remaining elements truncated to preserve token budget]"
            truncated = True

        token_est = len(content) // 4

        return DistilledObservation(
            level=PerceptionLevel.COMPACT_INTERACTIVE,
            tab_id=tab.tab_id,
            url=tab.url,
            title=tab.title,
            content=content,
            elements_count=len(accepted_nodes),
            token_estimate=token_est,
            noise_filtered_count=filtered_noise,
            truncated=truncated,
        )

    def compute_delta_observation(
        self,
        current_tab: TabState,
        previous_tab: Optional[TabState],
    ) -> DistilledObservation:
        """Generate a hyper-efficient delta observation containing only changes since last turn."""
        if not previous_tab:
            return self.distill_snapshot(current_tab)

        cur_refs = set(current_tab.elements_by_ref.keys())
        prev_refs = set(previous_tab.elements_by_ref.keys())

        added = cur_refs - prev_refs
        removed = prev_refs - cur_refs

        lines: list[str] = [
            f"=== Delta for Tab {current_tab.tab_id} ===",
            f"URL: {current_tab.url} (changed: {current_tab.url != previous_tab.url})",
        ]

        if current_tab.title != previous_tab.title:
            lines.append(f"Title: {current_tab.title}")

        if removed:
            lines.append(f"Removed Elements ({len(removed)}): {', '.join(sorted(removed)[:10])}")

        if added:
            lines.append(f"New Elements ({len(added)}):")
            for ref in sorted(added):
                el = current_tab.elements_by_ref[ref]
                if not self.is_boilerplate(el.name, el.role):
                    lines.append(f"  + {el.ref} [{el.role}] '{el.name}'")

        if not added and not removed and current_tab.url == previous_tab.url:
            lines.append("No structural DOM changes observed.")

        content = "\n".join(lines)
        token_est = len(content) // 4

        return DistilledObservation(
            level=PerceptionLevel.DELTA_SNAPSHOT,
            tab_id=current_tab.tab_id,
            url=current_tab.url,
            title=current_tab.title,
            content=content,
            elements_count=len(added),
            token_estimate=token_est,
            noise_filtered_count=0,
            truncated=False,
        )
