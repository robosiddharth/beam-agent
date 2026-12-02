"""Tests for BCIE Phase 1: Canonical World Model, Action IR, AST Security, and Shadow Mode."""

import json
import pytest
from pathlib import Path

from tools.computer_use.bcie.action_ir import (
    ActionPostcondition,
    ActionPrecondition,
    BeamAction,
    RiskLevel,
)
from tools.computer_use.bcie.exec_ast import (
    SecurityValidationError,
    parse_and_validate_exec_script,
)
from tools.computer_use.bcie.shadow_observer import (
    clear_shadow_state,
    get_last_shadow_state,
    record_shadow_action,
)
from tools.computer_use.bcie.world_model import (
    ApplicationContext,
    ComputerState,
    ObservationSource,
    UIElementNode,
    from_capture_result,
    normalize_role,
)


# ==============================================================================
# 1. Canonical UI World Model Tests
# ==============================================================================


def test_normalize_role():
    assert normalize_role("AXButton") == "button"
    assert normalize_role("UIA_ButtonControlTypeId") == "button"
    assert normalize_role("AXTextField") == "text_field"
    assert normalize_role("edit") == "text_field"
    assert normalize_role("AXCheckBox") == "checkbox"
    assert normalize_role("AXWindow") == "window"
    assert normalize_role("DialogSheet") == "dialog"
    assert normalize_role("UnknownControl") == "unknown"
    assert normalize_role("") == "unknown"


def test_computer_state_indexing_and_find():
    btn = UIElementNode(
        element_id="btn_1",
        role="button",
        raw_role="AXButton",
        label="Save Document",
        bounds=(100, 200, 80, 30),
        app="TextEdit",
    )
    txt = UIElementNode(
        element_id="txt_1",
        role="text_field",
        raw_role="AXTextField",
        label="Filename",
        bounds=(100, 150, 200, 25),
        app="TextEdit",
    )
    app_ctx = ApplicationContext(app_name="TextEdit", window_title="Untitled - TextEdit")
    state = ComputerState(active_app=app_ctx, elements=[btn, txt])

    # Find by role
    buttons = state.find(role="button")
    assert len(buttons) == 1
    assert buttons[0].element_id == "btn_1"

    # Find by label substring
    found = state.find(label="save")
    assert len(found) == 1
    assert found[0].label == "Save Document"

    # Find one
    one = state.find_one(role="text_field")
    assert one is not None
    assert one.element_id == "txt_1"

    # Not found
    assert state.find_one(role="checkbox") is None


def test_computer_state_diff():
    el1 = UIElementNode(element_id="e1", role="button", raw_role="AXButton", label="OK", bounds=(10, 10, 50, 20))
    el2 = UIElementNode(element_id="e2", role="button", raw_role="AXButton", label="Cancel", bounds=(70, 10, 50, 20))
    state1 = ComputerState(
        active_app=ApplicationContext(app_name="AppA", window_title="Dialog 1"),
        elements=[el1, el2],
    )

    # el2 removed, el3 added, el1 label changed
    el1_mod = UIElementNode(element_id="e1", role="button", raw_role="AXButton", label="Submit", bounds=(10, 10, 50, 20))
    el3 = UIElementNode(element_id="e3", role="button", raw_role="AXButton", label="Apply", bounds=(130, 10, 50, 20))
    state2 = ComputerState(
        active_app=ApplicationContext(app_name="AppA", window_title="Dialog 2"),
        elements=[el1_mod, el3],
    )

    diff = state2.diff(state1)
    assert diff.has_changes()
    assert diff.added_element_ids == ["e3"]
    assert diff.removed_element_ids == ["e2"]
    assert len(diff.modified_elements) == 1
    assert diff.modified_elements[0]["element_id"] == "e1"
    assert diff.window_title_changed is True
    assert "Dialog 2" in diff.summary


def test_from_capture_result():
    class MockUIElement:
        def __init__(self, index, role, label, bounds, app, pid, window_id):
            self.index = index
            self.role = role
            self.label = label
            self.bounds = bounds
            self.app = app
            self.pid = pid
            self.window_id = window_id
            self.attributes = {}
            self.element_token = "token_abc"

    class MockCaptureResult:
        def __init__(self):
            self.mode = "ax"
            self.width = 1920
            self.height = 1080
            self.app = "Calculator"
            self.window_title = "Calculator"
            self.elements = [
                MockUIElement(1, "AXButton", "7", (20, 50, 40, 40), "Calculator", 1234, 5678),
                MockUIElement(2, "AXButton", "+", (70, 50, 40, 40), "Calculator", 1234, 5678),
            ]
            self.png_b64 = None

    state = from_capture_result(MockCaptureResult(), epoch=2)
    assert state.epoch == 2
    assert state.active_app is not None
    assert state.active_app.app_name == "Calculator"
    assert len(state.elements) == 2
    assert state.elements[0].role == "button"
    assert state.elements[0].label == "7"
    assert state.elements[0].element_token == "token_abc"


# ==============================================================================
# 2. Action IR & Pre/Postconditions Tests
# ==============================================================================


def test_beam_action_from_legacy_args():
    legacy_args = {"action": "click", "coordinate": [250, 400], "app": "Notes"}
    action = BeamAction.from_legacy_args("click", legacy_args, session_id="sess_1", epoch=3)

    assert action.operation == "click"
    assert action.target.get("coordinates") == [250, 400]
    assert action.session_id == "sess_1"
    assert action.epoch == 3
    assert action.risk_level == RiskLevel.DESTRUCTIVE
    assert len(action.postconditions) >= 1
    assert action.idempotency_key != ""


def test_precondition_evaluation():
    el = UIElementNode(element_id="el_1", role="button", raw_role="AXButton", label="Search", bounds=(10, 10, 40, 20))
    state = ComputerState(
        active_app=ApplicationContext(app_name="Safari", window_title="Google Search"),
        elements=[el],
    )

    # Passing precondition
    p1 = ActionPrecondition(check_type="element_exists", target={"role": "button", "label": "Search"})
    ok, msg = p1.evaluate(state)
    assert ok is True

    # Failing precondition
    p2 = ActionPrecondition(check_type="element_exists", target={"role": "button", "label": "Download"})
    ok, msg = p2.evaluate(state)
    assert ok is False
    assert "not found" in msg

    # App active precondition
    p3 = ActionPrecondition(check_type="app_active", target={"app": "Safari"})
    ok, _ = p3.evaluate(state)
    assert ok is True


def test_postcondition_evaluation():
    before = ComputerState(elements=[])
    after = ComputerState(
        elements=[UIElementNode(element_id="new_btn", role="button", raw_role="AXButton", label="Done", bounds=(0, 0, 10, 10))]
    )

    post1 = ActionPostcondition(check_type="state_changed")
    ok, msg = post1.evaluate(before, after)
    assert ok is True
    assert "State changed" in msg

    post2 = ActionPostcondition(check_type="element_appeared", target={"role": "button", "label": "Done"})
    ok, _ = post2.evaluate(before, after)
    assert ok is True

    post3 = ActionPostcondition(check_type="element_disappeared", target={"role": "button", "label": "Done"})
    ok, _ = post3.evaluate(before, after)
    assert ok is False


# ==============================================================================
# 3. Secure AST Parser & Validator Tests
# ==============================================================================


def test_exec_ast_valid_script():
    script = """
computer.find(role="button", name="Save").click()
computer.type(name="SearchBox", text="Quarterly Report")
computer.click(x=150, y=300)
"""
    actions = parse_and_validate_exec_script(script, session_id="test_sess", epoch=1)
    assert len(actions) == 3
    assert actions[0].operation == "click"
    assert actions[0].target.get("name") == "Save"
    assert actions[1].operation == "type"
    assert actions[1].arguments.get("text") == "Quarterly Report"
    assert actions[2].operation == "click"
    assert actions[2].target.get("coordinates") == [150, 300]


def test_exec_ast_rejects_imports():
    with pytest.raises(SecurityValidationError, match="`import` statements are strictly forbidden"):
        parse_and_validate_exec_script("import os; os.system('calc')")

    with pytest.raises(SecurityValidationError, match="`from ... import` statements are strictly forbidden"):
        parse_and_validate_exec_script("from subprocess import Popen")


def test_exec_ast_rejects_dunders_and_reflection():
    with pytest.raises(SecurityValidationError, match="Dunder and private attribute"):
        parse_and_validate_exec_script("computer.__class__.__subclasses__()")


def test_exec_ast_rejects_eval_and_exec():
    with pytest.raises(SecurityValidationError, match="builtin 'eval'"):
        parse_and_validate_exec_script("eval('computer.click(1, 2)')")

    with pytest.raises(SecurityValidationError, match="builtin 'open'"):
        parse_and_validate_exec_script("open('/etc/passwd').read()")


def test_exec_ast_rejects_unbounded_loops():
    with pytest.raises(SecurityValidationError, match="Unbounded `while` loops"):
        parse_and_validate_exec_script("while True: computer.click(10, 10)")

    with pytest.raises(SecurityValidationError, match="exceeds maximum iterations"):
        parse_and_validate_exec_script("for i in range(100): computer.click(10, 10)")


# ==============================================================================
# 4. Shadow Observer Passive Telemetry Tests
# ==============================================================================


def test_shadow_observer_records_action(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.computer_use.bcie.shadow_observer._shadow_log_path", lambda: tmp_path / "shadow.jsonl")
    clear_shadow_state()

    class MockBackend:
        _last_app = "Finder"
        _last_window_title = "Documents"

    result_json = json.dumps({
        "ok": True,
        "action": "click",
        "elements": [
            {"role": "AXButton", "label": "New Folder", "bounds": [10, 20, 100, 30], "pid": 111, "window_id": 222}
        ]
    })

    record_shadow_action(
        backend=MockBackend(),
        action="click",
        args={"coordinate": [50, 25], "delivery_mode": "foreground"},
        session_id="session_alpha",
        epoch=1,
        result=result_json,
        started_at=0.0,
    )

    # Verify log entry written
    log_file = tmp_path / "shadow.jsonl"
    assert log_file.exists()
    lines = log_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1

    entry = json.loads(lines[0])
    assert entry["session_id"] == "session_alpha"
    assert entry["operation"] == "click"
    assert entry["risk_level"] == "destructive"
    assert entry["elements_observed"] == 1

    # Verify state cached in memory
    cached_state = get_last_shadow_state("session_alpha")
    assert cached_state is not None
    assert len(cached_state.elements) == 1
    assert cached_state.elements[0].label == "New Folder"


def test_handle_computer_use_triggers_bcie_shadow_record(tmp_path, monkeypatch):
    from unittest.mock import MagicMock, patch
    from tools.computer_use import tool

    monkeypatch.setattr("tools.computer_use.bcie.shadow_observer._shadow_log_path", lambda: tmp_path / "shadow_live.jsonl")
    clear_shadow_state()

    def fake_dispatch(backend, action, args, fence=None, session_id=None):
        return json.dumps({
            "ok": True,
            "action": action,
            "elements": [{"role": "AXButton", "label": "Save", "bounds": [50, 50, 40, 20]}]
        })

    with patch("tools.computer_use.tool._default_delivery", return_value="foreground"), \
         patch("tools.computer_use.tool._reject_unsafe", return_value=None), \
         patch("tools.computer_use.tool._action_budget_exceeded", return_value=False), \
         patch("tools.computer_use.tool._new_backend", return_value=MagicMock()), \
         patch("tools.computer_use.tool._request_approval", return_value=None), \
         patch("tools.computer_use.tool._dispatch", side_effect=fake_dispatch), \
         patch("tools.computer_use.audit.record"), \
         patch("tools.computer_use.settings.bcie_shadow_mode", return_value=True):

        res = tool.handle_computer_use({"action": "click", "coordinate": [50, 50]}, session_id="live_session_1")
        parsed = json.loads(res)
        assert parsed["ok"] is True

        log_file = tmp_path / "shadow_live.jsonl"
        assert log_file.exists()
        lines = log_file.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 1

        entry = json.loads(lines[0])
        assert entry["session_id"] == "live_session_1"
        assert entry["operation"] == "click"
        assert entry["elements_observed"] == 1
