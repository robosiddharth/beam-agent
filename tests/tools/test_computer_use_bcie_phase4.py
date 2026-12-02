"""Tests for BCIE Phase 4: Durable Execution Runtime, SQLite WAL Store, and Context Compaction."""

import json
import sqlite3
import pytest
from pathlib import Path

from tools.computer_use.bcie.action_ir import BeamAction, RiskLevel
from tools.computer_use.bcie.compaction import build_compacted_task_context
from tools.computer_use.bcie.contract import CriterionStatus, IntentCompiler, TaskContract
from tools.computer_use.bcie.runtime import DurableTaskStore, ReconciliationPlan
from tools.computer_use.bcie.verification import EvidenceRecord, VerificationTier
from tools.computer_use.bcie.world_model import ApplicationContext, ComputerState


# ==============================================================================
# 1. SQLite WAL Store & TaskContract Persistence
# ==============================================================================


def test_durable_task_store_save_and_get(tmp_path):
    db_file = tmp_path / "bcie_test.db"
    store = DurableTaskStore(db_file)

    contract = IntentCompiler.compile("""
1. Export sales data from accounting portal
2. Reconcile with local spreadsheet
3. Save to outputs/reconciliation.xlsx
""")
    store.save_task(contract)

    # Fetch back
    retrieved = store.get_task(contract.task_id)
    assert retrieved is not None
    assert retrieved.task_id == contract.task_id
    assert retrieved.goal == contract.goal
    assert len(retrieved.criteria) == 3
    assert len(retrieved.constraints) >= 2


def test_durable_checkpoints_lifecycle(tmp_path):
    db_file = tmp_path / "bcie_test.db"
    store = DurableTaskStore(db_file)

    task_id = "task_chk_123"
    state = ComputerState(
        active_app=ApplicationContext(app_name="Excel", window_title="Report.xlsx"),
    )

    # Create checkpoint 1
    cp1_id = store.create_checkpoint(
        task_id,
        epoch=1,
        trigger="milestone_1_done",
        verified_milestones=["crit_1"],
        pending_actions=["click_save"],
        state=state,
    )
    assert cp1_id.startswith("cp_")

    # Create checkpoint 2
    cp2_id = store.create_checkpoint(
        task_id,
        epoch=2,
        trigger="milestone_2_done",
        verified_milestones=["crit_1", "crit_2"],
        pending_actions=[],
        state=state,
    )

    # Latest checkpoint query
    latest = store.get_latest_checkpoint(task_id)
    assert latest is not None
    assert latest.checkpoint_id == cp2_id
    assert latest.epoch == 2
    assert latest.verified_milestones == ["crit_1", "crit_2"]
    assert latest.state_summary["active_app"]["app_name"] == "Excel"


# ==============================================================================
# 2. Action Ledger & Evidence Persistence
# ==============================================================================


def test_action_and_evidence_ledger(tmp_path):
    db_file = tmp_path / "bcie_test.db"
    store = DurableTaskStore(db_file)

    action = BeamAction(
        action_id="act_ledger_1",
        task_id="task_001",
        session_id="sess_001",
        epoch=1,
        operation="click",
        target={"label": "Download"},
        risk_level=RiskLevel.MEDIUM,
    )

    store.record_action_dispatch(action, status="dispatched")
    store.commit_action_result(action.action_id, status="verified", verification={"confidence": 0.95})

    evidence = EvidenceRecord(
        tier=VerificationTier.SEMANTIC,
        source="ax_tree",
        check_type="element_appeared",
        passed=True,
        message="Toast notification displayed",
    )
    store.record_evidence("task_001", action.action_id, evidence)

    # Assert database state
    with store._get_connection() as conn:
        a_row = conn.execute("SELECT * FROM action_ledger WHERE action_id = ?", (action.action_id,)).fetchone()
        assert a_row is not None
        assert a_row["status"] == "verified"
        assert json.loads(a_row["verification_json"])["confidence"] == 0.95

        e_row = conn.execute("SELECT * FROM evidence_ledger WHERE action_id = ?", (action.action_id,)).fetchone()
        assert e_row is not None
        assert e_row["tier"] == "semantic"
        assert e_row["passed"] == 1


# ==============================================================================
# 3. Interruption Recovery & Side-Effect Reconciliation Tests
# ==============================================================================


def test_reconciliation_clean_interruption(tmp_path):
    db_file = tmp_path / "bcie_test.db"
    store = DurableTaskStore(db_file)
    task_id = "task_clean"

    store.create_checkpoint(task_id, epoch=1, trigger="clean_stop", verified_milestones=["m1"])

    plan = store.reconcile_interrupted_task(task_id)
    assert plan.can_resume is True
    assert plan.status == "resumed_clean_boundary"
    assert plan.side_effect_occurred is False


def test_reconciliation_side_effect_already_occurred(tmp_path):
    db_file = tmp_path / "bcie_test.db"
    store = DurableTaskStore(db_file)
    task_id = "task_reconcile_file"

    target_file = tmp_path / "finished_report.xlsx"
    target_file.write_text("reconciled excel data", encoding="utf-8")

    store.create_checkpoint(task_id, epoch=1, trigger="before_save")

    # Action was dispatched but process terminated before commit
    save_action = BeamAction(
        action_id="act_save_uncommitted",
        task_id=task_id,
        operation="save",
        arguments={"file_path": str(target_file)},
        risk_level=RiskLevel.DESTRUCTIVE,
    )
    store.record_action_dispatch(save_action, status="dispatched")

    # Reconciliation detects the file actually exists on disk!
    plan = store.reconcile_interrupted_task(task_id)
    assert plan.can_resume is True
    assert plan.status == "resumed_already_done"
    assert plan.side_effect_occurred is True
    assert "skipping re-execution" in plan.next_step_hint


def test_reconciliation_side_effect_absent_needs_retry(tmp_path):
    db_file = tmp_path / "bcie_test.db"
    store = DurableTaskStore(db_file)
    task_id = "task_reconcile_retry"

    missing_file = tmp_path / "unwritten.xlsx"
    store.create_checkpoint(task_id, epoch=1, trigger="before_save")

    save_action = BeamAction(
        action_id="act_save_crashed",
        task_id=task_id,
        operation="save",
        arguments={"file_path": str(missing_file)},
        risk_level=RiskLevel.DESTRUCTIVE,
    )
    store.record_action_dispatch(save_action, status="dispatched")

    # File was never created; needs safe retry
    plan = store.reconcile_interrupted_task(task_id)
    assert plan.can_resume is True
    assert plan.status == "resumed_needs_retry"
    assert plan.side_effect_occurred is False
    assert "safe to re-attempt" in plan.next_step_hint


# ==============================================================================
# 4. Structured Task-Aware Context Compaction Tests
# ==============================================================================


def test_structured_context_compaction(tmp_path):
    db_file = tmp_path / "bcie_test.db"
    store = DurableTaskStore(db_file)

    contract = IntentCompiler.compile("""
1. Extract invoice records
2. Validate tax rates
3. Save summary
""")
    # Mark first milestone verified
    contract.criteria[0].status = CriterionStatus.VERIFIED
    store.save_task(contract)

    state = ComputerState(
        active_app=ApplicationContext(app_name="Chrome", window_title="Invoicing Portal - Stripe"),
    )

    summary = build_compacted_task_context(
        contract.task_id,
        store=store,
        current_state=state,
        uncertainties=["Invoice #1042 has pending credit hold"],
    )

    assert summary.task_id == contract.task_id
    assert summary.original_goal == contract.goal
    assert len(summary.verified_milestones) == 1
    assert len(summary.pending_milestones) == 2
    assert summary.current_application == "Chrome"
    assert summary.current_window_title == "Invoicing Portal - Stripe"
    assert "Validate tax rates" in summary.next_step_hint

    # Check Markdown block rendering
    md = summary.to_markdown_block()
    assert "### [BCIE Persistent Task State — Preserved Across Compaction]" in md
    assert "**North Star Goal**:" in md
    assert "[x] **crit_1**: Extract invoice records" in md
    assert "[ ] **crit_2**: Validate tax rates" in md
    assert "Active App: `Chrome`" in md
    assert "[!] Invoice #1042 has pending credit hold" in md
    assert "**Next Action Directive**:" in md
