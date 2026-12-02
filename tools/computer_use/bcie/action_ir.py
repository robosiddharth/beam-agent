"""Typed Action Intermediate Representation (Action IR) for BCIE.

Normalizes all high-level intents and model tool invocations into a
backend-independent, verifiable, and provenance-tracked execution format.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from tools.computer_use.bcie.world_model import ComputerState, normalize_role


class RiskLevel(str, Enum):
    LOW = "low"                    # Inspect, screenshot, move cursor
    MEDIUM = "medium"              # Non-destructive click, focus, scroll
    DESTRUCTIVE = "destructive"    # Typing, form submit, enter, drag
    IRREVERSIBLE = "irreversible"  # Delete file, overwrite, purchase, send email


@dataclass
class ActionPrecondition:
    """A requirement that must evaluate to True before an action is dispatched."""

    check_type: str                # element_exists, app_active, window_title_contains
    target: Dict[str, Any] = field(default_factory=dict)
    expected_value: Any = True

    def evaluate(self, state: Optional[ComputerState]) -> Tuple[bool, str]:
        if state is None:
            return True, "No state provided; skipping precondition."
        
        if self.check_type == "element_exists":
            role = self.target.get("role")
            label = self.target.get("label")
            matches = state.find(role=role, label=label)
            if not matches:
                return False, f"Precondition failed: element with role={role}, label={label} not found."
            return True, "Element exists."

        if self.check_type == "app_active":
            app = self.target.get("app") or ""
            curr_app = state.active_app.app_name if state.active_app else ""
            if app.lower() not in curr_app.lower():
                return False, f"Precondition failed: expected app '{app}', but '{curr_app}' is active."
            return True, f"App '{app}' is active."

        if self.check_type == "window_title_contains":
            pattern = (self.target.get("pattern") or "").lower()
            curr_title = (state.active_app.window_title if state.active_app else "").lower()
            if pattern not in curr_title:
                return False, f"Precondition failed: title '{curr_title}' does not contain '{pattern}'."
            return True, "Window title matches."

        return True, f"Unknown check_type '{self.check_type}', treating as satisfied."

    def to_dict(self) -> Dict[str, Any]:
        return {
            "check_type": self.check_type,
            "target": self.target,
            "expected_value": self.expected_value,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ActionPrecondition:
        return cls(
            check_type=data.get("check_type") or data.get("type", "element_exists"),
            target=data.get("target") or {},
            expected_value=data.get("expected_value", True),
        )


@dataclass
class ActionPostcondition:
    """An outcome that must evaluate to True for an action to be declared verified."""

    check_type: str                # element_disappeared, text_changed, state_changed, file_exists
    target: Dict[str, Any] = field(default_factory=dict)
    expected_value: Any = True

    def evaluate(self, before: Optional[ComputerState], after: Optional[ComputerState]) -> Tuple[bool, str]:
        if after is None:
            return False, "Postcondition failed: no post-action state observed."

        if self.check_type == "state_changed":
            diff = after.diff(before)
            if not diff.has_changes():
                return False, "Postcondition failed: no structural UI state changes detected."
            return True, f"State changed: {diff.summary}"

        if self.check_type == "element_disappeared":
            role = self.target.get("role")
            label = self.target.get("label")
            matches = after.find(role=role, label=label)
            if matches:
                return False, f"Postcondition failed: element role={role}, label={label} still visible."
            return True, "Element disappeared."

        if self.check_type == "element_appeared":
            role = self.target.get("role")
            label = self.target.get("label")
            matches = after.find(role=role, label=label)
            if not matches:
                return False, f"Postcondition failed: element role={role}, label={label} did not appear."
            return True, "Element appeared."

        if self.check_type == "window_title_contains":
            pattern = (self.target.get("pattern") or "").lower()
            curr_title = (after.active_app.window_title if after.active_app else "").lower()
            if pattern not in curr_title:
                return False, f"Postcondition failed: window title '{curr_title}' does not contain '{pattern}'."
            return True, f"Window title contains '{pattern}'."

        if self.check_type == "app_switched":
            target_app = (self.target.get("app") or "").lower()
            curr_app = (after.active_app.app_name if after.active_app else "").lower()
            if target_app not in curr_app:
                return False, f"Postcondition failed: expected app '{target_app}', but '{curr_app}' is active."
            return True, f"App switched to '{target_app}'."

        return True, f"Check '{self.check_type}' evaluated as passed."

    def to_dict(self) -> Dict[str, Any]:
        return {
            "check_type": self.check_type,
            "target": self.target,
            "expected_value": self.expected_value,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ActionPostcondition:
        return cls(
            check_type=data.get("check_type") or data.get("type", "state_changed"),
            target=data.get("target") or {},
            expected_value=data.get("expected_value", True),
        )


@dataclass
class BeamAction:
    """The canonical, typed unit of computer interaction."""

    action_id: str
    operation: str                         # click, double_click, type, press_hotkey, drag, wait, etc.
    task_id: str = ""
    session_id: str = ""
    epoch: int = 0
    target: Dict[str, Any] = field(default_factory=dict)
    arguments: Dict[str, Any] = field(default_factory=dict)
    preconditions: List[ActionPrecondition] = field(default_factory=list)
    postconditions: List[ActionPostcondition] = field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.LOW
    timeout_ms: int = 5000
    idempotency_key: str = ""
    compensation: Optional[str] = None
    created_at: float = field(default_factory=time.time)

    def __post_init__(self):
        if not self.idempotency_key:
            raw = f"{self.operation}:{self.target}:{self.arguments}:{self.session_id}:{self.epoch}"
            self.idempotency_key = hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:16]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action_id": self.action_id,
            "task_id": self.task_id,
            "session_id": self.session_id,
            "epoch": self.epoch,
            "operation": self.operation,
            "target": self.target,
            "arguments": self.arguments,
            "preconditions": [p.to_dict() for p in self.preconditions],
            "postconditions": [p.to_dict() for p in self.postconditions],
            "risk_level": self.risk_level.value,
            "timeout_ms": self.timeout_ms,
            "idempotency_key": self.idempotency_key,
            "compensation": self.compensation,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> BeamAction:
        preconditions = [ActionPrecondition.from_dict(p) for p in data.get("preconditions") or []]
        postconditions = [ActionPostcondition.from_dict(p) for p in data.get("postconditions") or []]
        risk_str = data.get("risk_level", "low")
        try:
            risk = RiskLevel(risk_str)
        except ValueError:
            risk = RiskLevel.LOW

        return cls(
            action_id=data.get("action_id") or f"act_{uuid.uuid4().hex[:12]}",
            task_id=data.get("task_id", ""),
            session_id=data.get("session_id", ""),
            epoch=int(data.get("epoch", 0)),
            operation=data.get("operation", "wait"),
            target=data.get("target") or {},
            arguments=data.get("arguments") or {},
            preconditions=preconditions,
            postconditions=postconditions,
            risk_level=risk,
            timeout_ms=int(data.get("timeout_ms", 5000)),
            idempotency_key=data.get("idempotency_key", ""),
            compensation=data.get("compensation"),
            created_at=float(data.get("created_at", time.time())),
        )

    @classmethod
    def from_legacy_args(
        cls,
        action: str,
        args: Dict[str, Any],
        session_id: str = "",
        epoch: int = 0,
        task_id: str = "",
    ) -> BeamAction:
        """Translate legacy computer_use(action=..., args=...) dict into typed BeamAction."""
        op = (action or "").strip().lower()
        target: Dict[str, Any] = {}
        arguments: Dict[str, Any] = dict(args)

        # Coordinate targets
        if "coordinate" in args and isinstance(args["coordinate"], (list, tuple)) and len(args["coordinate"]) >= 2:
            target["coordinates"] = [int(args["coordinate"][0]), int(args["coordinate"][1])]
        elif "x" in args and "y" in args:
            target["coordinates"] = [int(args["x"]), int(args["y"])]

        # SOM index / locator target
        if "index" in args:
            target["element_index"] = int(args["index"])
        if "role" in args:
            target["role"] = normalize_role(str(args["role"]))
        if "label" in args:
            target["label"] = str(args["label"])
        if "app" in args:
            target["app"] = str(args["app"])

        # Classify risk level
        destructive_ops = {"type", "press_hotkey", "drag", "click", "double_click", "middle_click", "right_click"}
        if op in destructive_ops:
            risk = RiskLevel.DESTRUCTIVE
        elif op in {"scroll", "focus_app"}:
            risk = RiskLevel.MEDIUM
        else:
            risk = RiskLevel.LOW

        # Generate default postcondition for destructive operations
        postconditions: List[ActionPostcondition] = []
        if risk == RiskLevel.DESTRUCTIVE:
            postconditions.append(ActionPostcondition(check_type="state_changed"))

        aid = f"act_{uuid.uuid4().hex[:12]}"
        return cls(
            action_id=aid,
            task_id=task_id,
            session_id=session_id,
            epoch=epoch,
            operation=op,
            target=target,
            arguments=arguments,
            preconditions=[],
            postconditions=postconditions,
            risk_level=risk,
            timeout_ms=int(args.get("timeout_ms", 5000)),
        )
