"""Browser Action Intermediate Representation (Action IR) and Adaptive Action Router for BBIE.

Normalizes model tool calls and intent into a typed, backend-agnostic execution format:
- Typed BrowserAction data model with risk classification, pre/postconditions.
- 4-Tier Adaptive Element Resolution Ladder:
    Priority 1: @eN element reference (fastest, direct agent-browser pointer).
    Priority 2: Semantic locator (match element by role + accessible name in TabState).
    Priority 3: CSS selector / XPath query.
    Priority 4: Visual coordinate click (x, y) from element bounding boxes.
- Automatic risk classification protecting payments, credentials, and destructive operations.
- Translation to agent-browser CLI commands.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

from tools.browser.bbie.world_model import (
    BrowserElementNode,
    BrowserStateDiff,
    SnapshotRefTracker,
    TabState,
)

logger = logging.getLogger(__name__)


class BrowserCommandType(str, Enum):
    OPEN = "open"
    CLICK = "click"
    TYPE = "type"
    SCROLL = "scroll"
    PRESS = "press"
    TAB = "tab"
    SNAPSHOT = "snapshot"
    EVAL = "eval"
    WAIT = "wait"
    EXTRACT = "extract"
    CLOSE = "close"


class BrowserRiskLevel(str, Enum):
    LOW = "low"            # Navigation, scroll, snapshot, extract
    MEDIUM = "medium"      # Text entry into benign inputs, tab switching
    HIGH = "high"          # Form submissions, file uploads, account edits
    CRITICAL = "critical"  # Checkout, payments, password updates, destructive actions


# Patterns indicating critical irreversible or high-risk actions
CRITICAL_ACTION_PATTERNS = [
    re.compile(r"\b(buy|purchase|checkout|pay|payment|place order|confirm order)\b", re.IGNORECASE),
    re.compile(r"\b(delete (account|project|team|data)|erase|destroy)\b", re.IGNORECASE),
    re.compile(r"\b(transfer funds|send money|wire)\b", re.IGNORECASE),
    re.compile(r"\b(change password|reset password|api key|secret key)\b", re.IGNORECASE),
]

HIGH_ACTION_PATTERNS = [
    re.compile(r"\b(submit|sign up|register|create account|save changes|publish)\b", re.IGNORECASE),
    re.compile(r"\b(send|post|tweet|publish now)\b", re.IGNORECASE),
    re.compile(r"\b(remove|unsubscribe|unlink)\b", re.IGNORECASE),
]


@dataclass
class BrowserPrecondition:
    """Evaluates whether the browser state satisfies requirements before dispatch."""

    check_type: str  # element_exists, url_matches, tab_active, not_challenged
    target: dict[str, Any] = field(default_factory=dict)
    expected_value: Any = True

    def evaluate(self, tab: Optional[TabState]) -> tuple[bool, str]:
        if not tab:
            return True, "No tab state provided; skipping precondition."

        if self.check_type == "element_exists":
            role = (self.target.get("role") or "").lower()
            name = (self.target.get("name") or "").lower()
            ref = self.target.get("ref") or ""

            if ref:
                if ref in tab.elements_by_ref:
                    return True, f"Element {ref} exists."
                return False, f"Precondition failed: element {ref} not found."

            if not role and not name:
                return False, "Precondition failed: no element locator criteria provided."

            for el in tab.elements_by_ref.values():
                if role and el.role.lower() != role:
                    continue
                if name and name not in el.name.lower():
                    continue
                return True, f"Matching element found ({el.ref})."

            return False, f"Precondition failed: element matching role='{role}', name='{name}' not found."

        if self.check_type == "url_matches":
            pattern = self.target.get("pattern", "")
            if not pattern or re.search(pattern, tab.url, re.IGNORECASE):
                return True, f"URL matches pattern '{pattern}'."
            return False, f"Precondition failed: URL '{tab.url}' does not match pattern '{pattern}'."

        if self.check_type == "tab_active":
            if tab.is_active:
                return True, "Tab is active."
            return False, f"Precondition failed: tab '{tab.tab_id}' is not currently active."

        return True, "Precondition satisfied."

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_type": self.check_type,
            "target": self.target,
            "expected_value": self.expected_value,
        }


@dataclass
class BrowserPostcondition:
    """Defines expected outcome to verify after action execution."""

    check_type: str  # url_changed, title_contains, element_value_matches, text_on_page
    target: dict[str, Any] = field(default_factory=dict)
    expected_value: Any = True

    def evaluate(
        self,
        tab: Optional[TabState],
        diff: Optional[BrowserStateDiff] = None,
    ) -> tuple[bool, str]:
        if not tab:
            return False, "No post-action tab state available."

        if self.check_type == "url_changed":
            if diff and diff.url_changed:
                return True, "URL successfully changed."
            return False, "Postcondition failed: URL did not change."

        if self.check_type == "title_contains":
            substr = str(self.expected_value).lower()
            if substr in tab.title.lower():
                return True, f"Title contains '{substr}'."
            return False, f"Postcondition failed: title '{tab.title}' missing '{substr}'."

        if self.check_type == "element_value_matches":
            ref = self.target.get("ref") or ""
            expected = str(self.expected_value).lower()
            el = tab.elements_by_ref.get(ref)
            if el and expected in el.name.lower():
                return True, f"Element {ref} reflects expected value."
            return False, f"Postcondition failed: element {ref} value mismatch."

        return True, "Postcondition satisfied."

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_type": self.check_type,
            "target": self.target,
            "expected_value": self.expected_value,
        }


@dataclass
class BrowserAction:
    """The canonical typed action intermediate representation."""

    action_id: str = field(default_factory=lambda: f"ba_{uuid.uuid4().hex[:8]}")
    task_id: str = "default_task"
    command: BrowserCommandType = BrowserCommandType.CLICK
    tab_id: str = "tab_1"
    target_ref: Optional[str] = None          # Priority 1: @eN
    semantic_locator: Optional[str] = None    # Priority 2: role/name (e.g. "button:Submit")
    css_selector: Optional[str] = None        # Priority 3: CSS selector
    coordinates: Optional[tuple[int, int]] = None # Priority 4: (x, y)
    params: dict[str, Any] = field(default_factory=dict)
    risk_level: BrowserRiskLevel = BrowserRiskLevel.LOW
    requires_approval: bool = False
    preconditions: list[BrowserPrecondition] = field(default_factory=list)
    postconditions: list[BrowserPostcondition] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "task_id": self.task_id,
            "command": self.command.value,
            "tab_id": self.tab_id,
            "target_ref": self.target_ref,
            "semantic_locator": self.semantic_locator,
            "css_selector": self.css_selector,
            "coordinates": list(self.coordinates) if self.coordinates else None,
            "params": self.params,
            "risk_level": self.risk_level.value,
            "requires_approval": self.requires_approval,
            "preconditions": [p.to_dict() for p in self.preconditions],
            "postconditions": [p.to_dict() for p in self.postconditions],
            "created_at": self.created_at,
        }


class AdaptiveActionRouter:
    """Resolves actions to execution targets via the 4-tier resolution ladder and manages risk."""

    @classmethod
    def classify_risk(
        cls,
        command: BrowserCommandType,
        target_name: str = "",
        params: Optional[dict[str, Any]] = None,
    ) -> tuple[BrowserRiskLevel, bool]:
        """Classify action risk and determine if explicit human/policy approval is required."""
        params = params or {}
        combined_text = f"{target_name} {params.get('text', '')} {params.get('url', '')}"

        # 1. Critical actions (Checkout, payments, password updates)
        for pat in CRITICAL_ACTION_PATTERNS:
            if pat.search(combined_text):
                return BrowserRiskLevel.CRITICAL, True

        # 2. High actions (Form submit, user register, post content)
        if command in {BrowserCommandType.CLICK, BrowserCommandType.PRESS}:
            for pat in HIGH_ACTION_PATTERNS:
                if pat.search(combined_text):
                    return BrowserRiskLevel.HIGH, True

        # 3. Medium actions (Typing text into input fields, tab management)
        if command in {BrowserCommandType.TYPE, BrowserCommandType.TAB}:
            return BrowserRiskLevel.MEDIUM, False

        # 4. Low actions (Navigation, snapshot, scrolling, extracting)
        return BrowserRiskLevel.LOW, False

    @classmethod
    def resolve_target(
        cls,
        action: BrowserAction,
        tab: Optional[TabState],
        ref_tracker: Optional[SnapshotRefTracker] = None,
        session_id: str = "default",
    ) -> tuple[str, str]:
        """Resolve the final execution target using the 4-tier resolution ladder.
        
        Returns:
            (target_identifier, resolution_tier)
        """
        # Priority 1: Direct @eN reference if valid and fresh
        if action.target_ref:
            is_valid = True
            if ref_tracker and tab:
                is_valid, _ = ref_tracker.is_ref_valid(
                    action.target_ref, session_id, tab.tab_id, tab.snapshot_generation
                )

            if is_valid and tab and action.target_ref in tab.elements_by_ref:
                return action.target_ref, "tier_1_ref"
            elif is_valid and not tab:
                # Blind dispatch when tab state is not available
                return action.target_ref, "tier_1_ref"

        # Priority 2: Semantic locator fallback (role:name or text match)
        if action.semantic_locator and tab:
            locator = action.semantic_locator
            target_role = ""
            target_name = locator
            if ":" in locator:
                target_role, target_name = locator.split(":", 1)
                target_role = target_role.strip().lower()
                target_name = target_name.strip().lower()

            for el in tab.elements_by_ref.values():
                if target_role and el.role.lower() != target_role:
                    continue
                if target_name and target_name.lower() in el.name.lower():
                    logger.info("Adaptive Action Router: Resolved semantic locator '%s' -> %s", locator, el.ref)
                    return el.ref, "tier_2_semantic"

        # Priority 3: CSS Selector
        if action.css_selector:
            return action.css_selector, "tier_3_css"

        # Priority 4: Visual Coordinate Fallback
        if action.coordinates:
            x, y = action.coordinates
            return f"{x},{y}", "tier_4_coordinates"

        # Fallback to whatever ref was provided
        return action.target_ref or "", "tier_1_ref"

    @classmethod
    def to_agent_browser_cli(
        cls,
        action: BrowserAction,
        tab: Optional[TabState] = None,
        ref_tracker: Optional[SnapshotRefTracker] = None,
        session_id: str = "default",
    ) -> tuple[str, list[str]]:
        """Translate a BrowserAction IR into native agent-browser CLI command and arguments."""
        target, _ = cls.resolve_target(action, tab, ref_tracker, session_id)
        cmd = action.command.value

        if action.command == BrowserCommandType.OPEN:
            url = action.params.get("url") or target
            return "open", [url]

        elif action.command == BrowserCommandType.CLICK:
            return "click", [target]

        elif action.command == BrowserCommandType.TYPE:
            text = action.params.get("text", "")
            return "type", [target, text]

        elif action.command == BrowserCommandType.SCROLL:
            direction = action.params.get("direction", "down")
            amount = str(action.params.get("amount", "300"))
            return "scroll", [direction, amount]

        elif action.command == BrowserCommandType.PRESS:
            key = action.params.get("key", "Enter")
            return "press", [key]

        elif action.command == BrowserCommandType.TAB:
            target_tab = action.params.get("target_tab") or target or action.tab_id
            return "tab", [target_tab]

        elif action.command == BrowserCommandType.SNAPSHOT:
            args = []
            if action.params.get("compact", True):
                args.extend(["-c", "-i"])
            return "snapshot", args

        elif action.command == BrowserCommandType.EVAL:
            expr = action.params.get("expression") or action.params.get("code") or ""
            return "eval", [expr]

        elif action.command == BrowserCommandType.CLOSE:
            return "close", []

        return cmd, [target] if target else []
