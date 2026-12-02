"""Tests for BCIE Phase 2: 5-Tier Verification Engine in Read-Only Shadow Mode."""

import json
import pytest
from pathlib import Path

from tools.computer_use.bcie.action_ir import (
    ActionPostcondition,
    BeamAction,
    RiskLevel,
)
from tools.computer_use.bcie.shadow_observer import (
    clear_shadow_state,
    record_shadow_action,
)
from tools.computer_use.bcie.verification import (
    VerificationEngine,
    VerificationStatus,
    VerificationTier,
)
from tools.computer_use.bcie.world_model import (
    ApplicationContext,
    ComputerState,
    UIElementNode,
)


# ==============================================================================
# 1. Tier 1: Deterministic Verification Tests (Filesystem)
# ==============================================================================


def test_deterministic_file_save_verified(tmp_path):
    target_file = tmp_path / "sales_report.xlsx"
    target_file.write_text("dummy report content", encoding="utf-8")

    action = BeamAction(
        action_id="act_save_1",
        operation="save",
        arguments={"file_path": str(target_file)},
        risk_level=RiskLevel.DESTRUCTIVE,
    )

    verifier = VerificationEngine()
    verdict = verifier.verify(action)

    assert verdict.status == VerificationStatus.VERIFIED
    assert verdict.confidence >= 0.95
    assert len(verdict.evidence) == 1
    assert verdict.evidence[0].tier == VerificationTier.DETERMINISTIC
    assert verdict.evidence[0].check_type == "file_exists_and_non_empty"
    assert verdict.evidence[0].passed is True


def test_deterministic_file_save_failed_when_missing(tmp_path):
    missing_file = tmp_path / "never_created.xlsx"

    action = BeamAction(
        action_id="act_save_2",
        operation="save",
        arguments={"file_path": str(missing_file)},
        risk_level=RiskLevel.DESTRUCTIVE,
    )

    verifier = VerificationEngine()
    verdict = verifier.verify(action)

    assert verdict.status == VerificationStatus.FAILED
    assert verdict.confidence >= 0.90
    assert len(verdict.evidence) == 1
    assert verdict.evidence[0].passed is False
    assert "missing or empty" in verdict.evidence[0].message


def test_deterministic_file_delete_verified(tmp_path):
    deleted_file = tmp_path / "obsolete.tmp"
    # Ensure file is absent
    if deleted_file.exists():
        deleted_file.unlink()

    action = BeamAction(
        action_id="act_del_1",
        operation="delete",
        arguments={"file_path": str(deleted_file)},
        risk_level=RiskLevel.DESTRUCTIVE,
    )

    verifier = VerificationEngine()
    verdict = verifier.verify(action)

    assert verdict.status == VerificationStatus.VERIFIED
    assert verdict.evidence[0].check_type == "file_deleted"
    assert verdict.evidence[0].passed is True


# ==============================================================================
# 2. Tier 2: Semantic Verification Tests (Accessibility Tree)
# ==============================================================================


def test_semantic_element_appeared():
    before = ComputerState(elements=[])
    dialog_btn = UIElementNode(element_id="btn_ok", role="button", raw_role="AXButton", label="Confirm")
    after = ComputerState(elements=[dialog_btn])

    action = BeamAction(
        action_id="act_open_dialog",
        operation="click",
        postconditions=[ActionPostcondition(check_type="element_appeared", target={"role": "button", "label": "Confirm"})],
        risk_level=RiskLevel.DESTRUCTIVE,
    )

    verifier = VerificationEngine()
    verdict = verifier.verify(action, before_state=before, after_state=after)

    assert verdict.status == VerificationStatus.VERIFIED
    assert any(e.tier == VerificationTier.SEMANTIC and e.check_type == "element_appeared" and e.passed for e in verdict.evidence)


def test_semantic_element_disappeared():
    dialog_node = UIElementNode(element_id="modal_1", role="dialog", raw_role="AXDialog", label="Save Warning")
    before = ComputerState(elements=[dialog_node])
    after = ComputerState(elements=[])

    action = BeamAction(
        action_id="act_dismiss_dialog",
        operation="click",
        postconditions=[ActionPostcondition(check_type="element_disappeared", target={"role": "dialog", "label": "Save Warning"})],
        risk_level=RiskLevel.DESTRUCTIVE,
    )

    verifier = VerificationEngine()
    verdict = verifier.verify(action, before_state=before, after_state=after)

    assert verdict.status == VerificationStatus.VERIFIED
    assert any(e.tier == VerificationTier.SEMANTIC and e.check_type == "element_disappeared" and e.passed for e in verdict.evidence)


def test_semantic_type_field_value_verified():
    before = ComputerState(elements=[])
    input_field = UIElementNode(
        element_id="search_box",
        role="text_field",
        raw_role="AXTextField",
        label="Q3 Revenue Analysis",
    )
    after = ComputerState(elements=[input_field])

    action = BeamAction(
        action_id="act_type_1",
        operation="type",
        target={"role": "text_field", "label": "search_box"},
        arguments={"text": "Q3 Revenue Analysis"},
        risk_level=RiskLevel.DESTRUCTIVE,
    )

    verifier = VerificationEngine()
    verdict = verifier.verify(action, before_state=before, after_state=after)

    assert verdict.status == VerificationStatus.VERIFIED
    field_ev = [e for e in verdict.evidence if e.check_type == "field_value_updated"]
    assert len(field_ev) == 1
    assert field_ev[0].passed is True


def test_semantic_window_title_postcondition():
    before = ComputerState(active_app=ApplicationContext(app_name="Code", window_title="old.py"))
    after = ComputerState(active_app=ApplicationContext(app_name="Code", window_title="new_report.py - Visual Studio Code"))

    action = BeamAction(
        action_id="act_tab_switch",
        operation="click",
        postconditions=[ActionPostcondition(check_type="window_title_contains", target={"pattern": "new_report.py"})],
        risk_level=RiskLevel.MEDIUM,
    )

    verifier = VerificationEngine()
    verdict = verifier.verify(action, before_state=before, after_state=after)

    assert verdict.status == VerificationStatus.VERIFIED
    title_ev = [e for e in verdict.evidence if e.check_type == "window_title_contains"]
    assert len(title_ev) == 1
    assert title_ev[0].passed is True


def test_semantic_app_switched_postcondition():
    before = ComputerState(active_app=ApplicationContext(app_name="Slack", window_title="General"))
    after = ComputerState(active_app=ApplicationContext(app_name="Excel", window_title="Book1 - Excel"))

    action = BeamAction(
        action_id="act_focus_excel",
        operation="focus_app",
        postconditions=[ActionPostcondition(check_type="app_switched", target={"app": "Excel"})],
        risk_level=RiskLevel.MEDIUM,
    )

    verifier = VerificationEngine()
    verdict = verifier.verify(action, before_state=before, after_state=after)

    assert verdict.status == VerificationStatus.VERIFIED
    app_ev = [e for e in verdict.evidence if e.check_type == "app_switched"]
    assert len(app_ev) == 1
    assert app_ev[0].passed is True


# ==============================================================================
# 3. Tier 3: Selective Visual Verification Tests
# ==============================================================================


def test_visual_verification_crop_change():
    crop_before = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    crop_after = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="

    action = BeamAction(action_id="act_vis_1", operation="click", risk_level=RiskLevel.DESTRUCTIVE)
    verifier = VerificationEngine()
    verdict = verifier.verify(
        action,
        extra_context={"visual_before": crop_before, "visual_after": crop_after},
    )

    assert verdict.status == VerificationStatus.VERIFIED
    visual_ev = [e for e in verdict.evidence if e.tier == VerificationTier.VISUAL]
    assert len(visual_ev) == 1
    assert visual_ev[0].passed is True


# ==============================================================================
# 4. Low-Risk & Uncertain Actions
# ==============================================================================


def test_low_risk_action_not_applicable():
    action = BeamAction(action_id="act_wait", operation="wait", risk_level=RiskLevel.LOW)
    verifier = VerificationEngine()
    verdict = verifier.verify(action)

    assert verdict.status == VerificationStatus.NOT_APPLICABLE
    assert verdict.confidence == 1.0


# ==============================================================================
# 5. Shadow Observer Telemetry Integration
# ==============================================================================


def test_shadow_observer_records_verification_verdict(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.computer_use.bcie.shadow_observer._shadow_log_path", lambda: tmp_path / "shadow_p2.jsonl")
    clear_shadow_state()

    class MockBackend:
        _last_app = "Notes"
        _last_window_title = "Notes"

    # Action result includes element indicating success
    result_json = json.dumps({
        "ok": True,
        "action": "click",
        "elements": [
            {"role": "AXButton", "label": "Save", "bounds": [50, 50, 40, 20]}
        ]
    })

    record_shadow_action(
        backend=MockBackend(),
        action="click",
        args={"coordinate": [50, 50]},
        session_id="shadow_sess_p2",
        epoch=1,
        result=result_json,
        started_at=0.0,
    )

    log_file = tmp_path / "shadow_p2.jsonl"
    assert log_file.exists()
    lines = log_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1

    entry = json.loads(lines[0])
    assert "verification" in entry
    v = entry["verification"]
    assert "status" in v
    assert "confidence" in v
    assert "evidence" in v
    assert isinstance(v["evidence"], list)
