"""Tests for BCIE Phase 3: Task Contracts, Hierarchical Planner, and computer_exec Engine."""

import json
import pytest
from unittest.mock import MagicMock, patch

from tools.computer_use.bcie.action_ir import BeamAction, RiskLevel
from tools.computer_use.bcie.contract import CriterionStatus, IntentCompiler, TaskContract
from tools.computer_use.bcie.exec_engine import execute_script
from tools.computer_use.bcie.planner import HierarchicalPlanner, Milestone, MilestoneStatus, TaskDAG
from tools.computer_use.bcie.verification import EvidenceRecord, VerificationStatus, VerificationTier
from tools.computer_use.tool import check_computer_exec_requirements, handle_computer_exec


# ==============================================================================
# 1. Intent Compiler and TaskContract Tests
# ==============================================================================


def test_intent_compiler_and_task_contract():
    prompt = """
1. Open Excel and load the January sales data.
2. Calculate the monthly totals and create a chart.
3. Save the finished report to Downloads/January_Report.xlsx.
"""
    contract = IntentCompiler.compile(prompt)

    assert contract.task_id.startswith("task_")
    assert "Excel" in contract.environment
    assert len(contract.criteria) == 3
    assert "January sales data" in contract.criteria[0].description
    assert contract.is_completed() is False
    assert contract.progress_fraction() == 0.0

    # Mark first criterion verified
    contract.criteria[0].mark_verified([
        EvidenceRecord(
            tier=VerificationTier.SEMANTIC,
            source="ax_tree",
            check_type="element_appeared",
            passed=True,
            message="Excel workbook loaded",
        )
    ])
    assert contract.criteria[0].status == CriterionStatus.VERIFIED
    assert contract.progress_fraction() == pytest.approx(1 / 3, 0.01)

    # Serialization roundtrip
    data = contract.to_dict()
    restored = TaskContract.from_dict(data)
    assert restored.task_id == contract.task_id
    assert restored.goal == contract.goal
    assert len(restored.criteria) == 3


# ==============================================================================
# 2. Task DAG Dependency Resolution Tests
# ==============================================================================


def test_task_dag_dependency_resolution():
    contract = IntentCompiler.compile("""
1. Fetch dataset
2. Process statistics
3. Generate graph
""")
    dag = TaskDAG.from_contract(contract)

    # Initially, only the first milestone is runnable
    runnable = dag.get_runnable()
    assert len(runnable) == 1
    m1 = runnable[0]
    assert "Fetch dataset" in m1.description

    # Mark m1 completed -> m2 becomes runnable
    dag.mark_completed(m1.milestone_id, [])
    runnable_2 = dag.get_runnable()
    assert len(runnable_2) == 1
    m2 = runnable_2[0]
    assert "Process statistics" in m2.description

    # Mark m2 completed -> m3 becomes runnable
    dag.mark_completed(m2.milestone_id, [])
    runnable_3 = dag.get_runnable()
    assert len(runnable_3) == 1
    m3 = runnable_3[0]
    assert "Generate graph" in m3.description

    # Complete all
    dag.mark_completed(m3.milestone_id, [])
    assert dag.is_all_completed() is True


# ==============================================================================
# 3. Hierarchical Planner Adaptive Replanning Tests
# ==============================================================================


def test_hierarchical_planner_adaptive_replanning():
    contract = IntentCompiler.compile("Create report")
    planner = HierarchicalPlanner(contract)

    # Failed click action triggers alternate accessible strategy
    failed_click = BeamAction(action_id="act_fail_1", operation="click", target={"label": "Export"})
    recovery = planner.handle_action_failure(failed_click, "Element occluded")

    assert len(recovery) == 2
    assert recovery[0].operation == "screenshot"
    assert recovery[1].operation == "press_hotkey"
    assert recovery[1].arguments.get("key") == "return"
    assert len(planner.replan_history) == 1


# ==============================================================================
# 4. Bounded computer_exec Execution Engine Tests
# ==============================================================================


def test_exec_engine_valid_script():
    script = """
computer.click(x=100, y=200)
computer.type(name="search_field", text="quarterly_report")
computer.wait(0.5)
"""
    dispatched_actions = []

    def mock_dispatch(backend, action, args, fence=None, session_id=None):
        dispatched_actions.append((action, args))
        return json.dumps({"ok": True, "action": action})

    res = execute_script(
        script,
        backend=MagicMock(),
        session_id="test_exec_sess",
        epoch=1,
        dispatch_fn=mock_dispatch,
    )

    assert res["ok"] is True
    assert res["executed_count"] == 3
    assert len(dispatched_actions) == 3
    assert dispatched_actions[0][0] == "click"
    assert dispatched_actions[0][1]["coordinate"] == [100, 200]
    assert dispatched_actions[1][0] == "type"
    assert dispatched_actions[1][1]["text"] == "quarterly_report"


def test_exec_engine_security_rejection():
    malicious = "import os; os.system('calc')"
    res = execute_script(malicious, backend=MagicMock())

    assert res["ok"] is False
    assert res["code"] == "security_validation_failed"
    assert "strictly forbidden" in res["error"]
    assert res["executed_count"] == 0


def test_exec_engine_halts_on_human_takeover():
    script = """
computer.click(x=10, y=10)
computer.click(x=20, y=20)
"""
    call_count = 0

    def mock_fence():
        nonlocal call_count
        call_count += 1
        if call_count >= 2:
            raise RuntimeError("Human took over the mouse")

    res = execute_script(
        script,
        backend=MagicMock(),
        session_id="sess_fence",
        fence_fn=mock_fence,
    )

    assert res["ok"] is False
    assert res["code"] == "human_has_control"
    assert "Human took over" in res["error"]
    assert res["executed_count"] < 2


def test_exec_engine_halts_on_budget_exceeded():
    script = """
computer.click(x=10, y=10)
computer.click(x=20, y=20)
"""
    budget_count = 0

    def mock_budget(sid):
        nonlocal budget_count
        budget_count += 1
        return budget_count > 1  # 2nd action exceeds budget

    res = execute_script(
        script,
        backend=MagicMock(),
        session_id="sess_budget",
        budget_check_fn=mock_budget,
    )

    assert res["ok"] is False
    assert res["code"] == "action_budget_exceeded"
    assert res["executed_count"] == 1


# ==============================================================================
# 5. Live handle_computer_exec & Tool Requirements Tests
# ==============================================================================


def test_handle_computer_exec_live_call():
    script = "computer.click(x=50, y=50)"
    lease_ticket = MagicMock()
    lease_ticket.epoch = 1

    with patch("tools.computer_use.settings.bcie_exec_enabled", return_value=True), \
         patch("tools.bot_desktop.lease.assert_agent_may_act", return_value=lease_ticket), \
         patch("tools.bot_desktop.lease.get", return_value=lease_ticket), \
         patch("tools.bot_desktop.runtime.ensure_started_for_tool"), \
         patch("tools.computer_use.tool._backend_for_call"), \
         patch("tools.computer_use.tool._action_budget_exceeded", return_value=False), \
         patch("tools.computer_use.tool._request_approval", return_value=None), \
         patch("tools.computer_use.tool._dispatch", return_value='{"ok": true}'), \
         patch("tools.computer_use.audit.record"):

        raw_res = handle_computer_exec({"code": script}, session_id="test_sess_exec")
        res = json.loads(raw_res)
        assert res["ok"] is True
        assert res["executed_count"] == 1
        assert res["executed_count"] == 1


def test_check_computer_exec_requirements():
    with patch("tools.computer_use.tool.check_computer_use_requirements", return_value=True), \
         patch("tools.computer_use.settings.bcie_exec_enabled", return_value=True):
        assert check_computer_exec_requirements() is True

    with patch("tools.computer_use.tool.check_computer_use_requirements", return_value=True), \
         patch("tools.computer_use.settings.bcie_exec_enabled", return_value=False):
        assert check_computer_exec_requirements() is False
