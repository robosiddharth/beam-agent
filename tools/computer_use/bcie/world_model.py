"""Canonical UI World Model for Beam Computer Intelligence Engine (BCIE).

Maintains a unified, provenance-tracked representation of the computer state
across native application APIs, browser DOM, OS accessibility trees, and vision.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple


class ObservationSource(str, Enum):
    NATIVE_API = "native_api"
    DOM = "dom"
    ACCESSIBILITY = "accessibility"
    KEYBOARD_EVENT = "keyboard_event"
    VISION = "vision"
    INFERRED = "inferred"


def normalize_role(raw_role: str) -> str:
    """Map OS/framework-specific accessibility roles to canonical semantic roles."""
    raw = (raw_role or "").strip().lower()
    if not raw:
        return "unknown"
    if "button" in raw:
        return "button"
    if any(k in raw for k in ("text_field", "textfield", "edit", "textbox", "input")):
        return "text_field"
    if any(k in raw for k in ("checkbox", "check_box")):
        return "checkbox"
    if any(k in raw for k in ("radio_button", "radiobutton")):
        return "radio_button"
    if any(k in raw for k in ("combobox", "combo_box", "dropdown", "select")):
        return "combobox"
    if any(k in raw for k in ("menu_item", "menuitem")):
        return "menu_item"
    if "menu" in raw:
        return "menu"
    if any(k in raw for k in ("dialog", "sheet", "modal")):
        return "dialog"
    if "window" in raw:
        return "window"
    if any(k in raw for k in ("link", "hyperlink")):
        return "link"
    if any(k in raw for k in ("static_text", "statictext", "label", "text")):
        return "static_text"
    if any(k in raw for k in ("table", "grid")):
        return "table"
    if any(k in raw for k in ("row", "cell", "item")):
        return "item"
    if any(k in raw for k in ("scroll_area", "scrollarea", "scroll_pane", "scrollbar")):
        return "scroll_area"
    if any(k in raw for k in ("tab", "tab_item")):
        return "tab"
    if "group" in raw:
        return "group"
    return "unknown"


@dataclass
class UIElementNode:
    """One canonical UI element in the World Model."""

    element_id: str
    role: str                              # Canonical semantic role
    raw_role: str                          # Native OS/AX role
    label: str = ""                        # Accessibility title / text / value
    bounds: tuple[int, int, int, int] = (0, 0, 0, 0)  # (x, y, w, h)
    source: ObservationSource = ObservationSource.ACCESSIBILITY
    confidence: float = 1.0
    app: str = ""
    pid: int = 0
    window_id: int = 0
    locator: str = ""                      # Path or selector string
    attributes: dict[str, Any] = field(default_factory=dict)
    children: list[UIElementNode] = field(default_factory=list)
    focused: bool = False
    is_interactive: bool = True
    element_token: Optional[str] = None    # Opaque driver token if provided

    def to_dict(self) -> dict[str, Any]:
        return {
            "element_id": self.element_id,
            "role": self.role,
            "raw_role": self.raw_role,
            "label": self.label,
            "bounds": list(self.bounds),
            "source": self.source.value,
            "confidence": self.confidence,
            "app": self.app,
            "pid": self.pid,
            "window_id": self.window_id,
            "locator": self.locator,
            "focused": self.focused,
            "is_interactive": self.is_interactive,
            "attributes": self.attributes,
        }


@dataclass
class ApplicationContext:
    """Identifies the active top-level application and window."""

    app_name: str
    bundle_id: str = ""
    pid: int = 0
    window_title: str = ""
    window_id: int = 0
    is_active: bool = True
    url: Optional[str] = None
    document_path: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "app_name": self.app_name,
            "bundle_id": self.bundle_id,
            "pid": self.pid,
            "window_title": self.window_title,
            "window_id": self.window_id,
            "is_active": self.is_active,
            "url": self.url,
            "document_path": self.document_path,
        }


@dataclass
class StateDiff:
    """Difference between two canonical computer states."""

    added_element_ids: list[str] = field(default_factory=list)
    removed_element_ids: list[str] = field(default_factory=list)
    modified_elements: list[dict[str, Any]] = field(default_factory=list)
    active_app_changed: bool = False
    window_title_changed: bool = False
    summary: str = ""

    def has_changes(self) -> bool:
        return bool(
            self.added_element_ids
            or self.removed_element_ids
            or self.modified_elements
            or self.active_app_changed
            or self.window_title_changed
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "added_count": len(self.added_element_ids),
            "removed_count": len(self.removed_element_ids),
            "modified_count": len(self.modified_elements),
            "active_app_changed": self.active_app_changed,
            "window_title_changed": self.window_title_changed,
            "summary": self.summary,
        }


@dataclass
class ComputerState:
    """Canonical UI snapshot of the computer environment at a single point in time."""

    epoch: int = 0
    timestamp: float = field(default_factory=time.time)
    environment: dict[str, Any] = field(default_factory=dict)
    active_app: Optional[ApplicationContext] = None
    focused_element: Optional[UIElementNode] = None
    elements: list[UIElementNode] = field(default_factory=list)
    elements_by_id: dict[str, UIElementNode] = field(default_factory=dict)
    screenshot_hash: Optional[str] = None
    provenance: dict[str, str] = field(default_factory=dict)
    state_version: int = 1

    def __post_init__(self):
        if not self.elements_by_id and self.elements:
            self.elements_by_id = {el.element_id: el for el in self.elements}

    def find(
        self,
        role: Optional[str] = None,
        label: Optional[str] = None,
        app: Optional[str] = None,
        exact_label: bool = False,
    ) -> list[UIElementNode]:
        """Find matching elements in the current canonical state."""
        matches: list[UIElementNode] = []
        target_role = normalize_role(role) if role else None
        target_label = (label or "").strip().lower()

        for el in self.elements:
            if target_role and el.role != target_role:
                continue
            if app and (el.app or "").lower() != app.lower():
                continue
            if target_label:
                node_label = (el.label or "").strip().lower()
                if exact_label:
                    if node_label != target_label:
                        continue
                else:
                    if target_label not in node_label:
                        continue
            matches.append(el)
        return matches

    def find_one(
        self,
        role: Optional[str] = None,
        label: Optional[str] = None,
        app: Optional[str] = None,
        exact_label: bool = False,
    ) -> Optional[UIElementNode]:
        """Find the first matching element, or None."""
        results = self.find(role=role, label=label, app=app, exact_label=exact_label)
        return results[0] if results else None

    def diff(self, previous: Optional[ComputerState]) -> StateDiff:
        """Compute the structural delta between this state and a prior state."""
        if previous is None:
            return StateDiff(
                added_element_ids=list(self.elements_by_id.keys()),
                summary=f"Initial state with {len(self.elements)} elements.",
            )

        prev_ids = set(previous.elements_by_id.keys())
        curr_ids = set(self.elements_by_id.keys())

        added = list(curr_ids - prev_ids)
        removed = list(prev_ids - curr_ids)
        modified: list[dict[str, Any]] = []

        common = prev_ids & curr_ids
        for eid in common:
            p_node = previous.elements_by_id[eid]
            c_node = self.elements_by_id[eid]
            changes: dict[str, Any] = {}
            if p_node.label != c_node.label:
                changes["label"] = {"before": p_node.label, "after": c_node.label}
            if p_node.bounds != c_node.bounds:
                changes["bounds"] = {"before": p_node.bounds, "after": c_node.bounds}
            if p_node.focused != c_node.focused:
                changes["focused"] = {"before": p_node.focused, "after": c_node.focused}
            if changes:
                modified.append({"element_id": eid, "changes": changes})

        app_changed = False
        title_changed = False
        if previous.active_app and self.active_app:
            app_changed = previous.active_app.app_name != self.active_app.app_name
            title_changed = previous.active_app.window_title != self.active_app.window_title
        elif bool(previous.active_app) != bool(self.active_app):
            app_changed = True

        summary_parts = []
        if app_changed and self.active_app:
            summary_parts.append(f"active app switched to {self.active_app.app_name}")
        if title_changed and self.active_app:
            summary_parts.append(f"window title changed to '{self.active_app.window_title}'")
        if added:
            summary_parts.append(f"+{len(added)} elements")
        if removed:
            summary_parts.append(f"-{len(removed)} elements")
        if modified:
            summary_parts.append(f"~{len(modified)} modified")

        summary = "; ".join(summary_parts) if summary_parts else "No structural UI changes detected."
        return StateDiff(
            added_element_ids=added,
            removed_element_ids=removed,
            modified_elements=modified,
            active_app_changed=app_changed,
            window_title_changed=title_changed,
            summary=summary,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "epoch": self.epoch,
            "timestamp": self.timestamp,
            "environment": self.environment,
            "active_app": self.active_app.to_dict() if self.active_app else None,
            "focused_element_id": self.focused_element.element_id if self.focused_element else None,
            "element_count": len(self.elements),
            "screenshot_hash": self.screenshot_hash,
            "provenance": self.provenance,
            "state_version": self.state_version,
        }


def make_element_id(app: str, pid: int, window_id: int, role: str, label: str, bounds: tuple[int, int, int, int], idx: int) -> str:
    """Generate a deterministic, content-addressable ID for a UI element."""
    raw = f"{app}:{pid}:{window_id}:{role}:{label}:{bounds}:{idx}"
    return hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:16]


def from_capture_result(cap: Any, epoch: int = 0) -> ComputerState:
    """Construct a ComputerState from a backend CaptureResult object."""
    raw_elements = getattr(cap, "elements", None) or []
    app_name = getattr(cap, "app", "") or ""
    window_title = getattr(cap, "window_title", "") or ""
    width = getattr(cap, "width", 0)
    height = getattr(cap, "height", 0)

    nodes: list[UIElementNode] = []
    pid = 0
    window_id = 0

    for idx, el in enumerate(raw_elements):
        el_pid = getattr(el, "pid", 0)
        el_win = getattr(el, "window_id", 0)
        if el_pid and not pid:
            pid = el_pid
        if el_win and not window_id:
            window_id = el_win

        raw_role = getattr(el, "role", "") or ""
        label = getattr(el, "label", "") or ""
        bounds = tuple(getattr(el, "bounds", (0, 0, 0, 0)))
        el_app = getattr(el, "app", "") or app_name
        token = getattr(el, "element_token", None)
        attrs = getattr(el, "attributes", {}) or {}

        eid = make_element_id(el_app, el_pid, el_win, raw_role, label, bounds, getattr(el, "index", idx))
        node = UIElementNode(
            element_id=eid,
            role=normalize_role(raw_role),
            raw_role=raw_role,
            label=label,
            bounds=bounds,
            source=ObservationSource.ACCESSIBILITY,
            confidence=1.0,
            app=el_app,
            pid=el_pid,
            window_id=el_win,
            locator=f"ax://{el_app}/{raw_role}[{idx}]",
            attributes=attrs,
            element_token=token,
            is_interactive=True,
        )
        nodes.append(node)

    app_ctx = None
    if app_name or window_title or pid:
        app_ctx = ApplicationContext(
            app_name=app_name,
            pid=pid,
            window_title=window_title,
            window_id=window_id,
            is_active=True,
        )

    # Compute screenshot hash if base64 png is present
    png_b64 = getattr(cap, "png_b64", None)
    img_hash = None
    if isinstance(png_b64, str):
        img_hash = hashlib.sha256(png_b64.encode("ascii")).hexdigest()[:16]
    elif isinstance(png_b64, bytes):
        img_hash = hashlib.sha256(png_b64).hexdigest()[:16]

    return ComputerState(
        epoch=epoch,
        timestamp=time.time(),
        environment={"width": width, "height": height},
        active_app=app_ctx,
        elements=nodes,
        screenshot_hash=img_hash,
        provenance={"elements": ObservationSource.ACCESSIBILITY.value},
    )
