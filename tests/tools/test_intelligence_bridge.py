"""Unit and integration tests for tools.intelligence_bridge."""

import pytest
from tools.intelligence_bridge import (
    CrossEngineArtifact,
    CrossEngineEvidenceBus,
    CrossEngineOrchestrator,
    ExecutionDomain,
    IntentDomainClassifier,
    MilestoneExecutionStatus,
    UnifiedHumanTakeoverGuard,
    UnifiedMilestone,
    UnifiedTaskContract,
)


def test_intent_domain_classifier():
    # Browser only
    assert IntentDomainClassifier.classify("Open https://github.com and check issues") == ExecutionDomain.BROWSER
    assert IntentDomainClassifier.classify("Search Google for rust tutorial") == ExecutionDomain.BROWSER

    # Desktop only
    assert IntentDomainClassifier.classify("Open notepad and write notes") == ExecutionDomain.DESKTOP
    assert IntentDomainClassifier.classify("Check CPU usage in task manager") == ExecutionDomain.DESKTOP

    # Cross-modal
    assert (
        IntentDomainClassifier.classify("Download the sales report from https://internal.company.com and open it in Excel")
        == ExecutionDomain.CROSS_MODAL
    )
    assert (
        IntentDomainClassifier.classify("Navigate to portal in browser and copy the key into desktop terminal")
        == ExecutionDomain.CROSS_MODAL
    )


def test_artifact_serialization():
    art = CrossEngineArtifact(
        artifact_id="art_1",
        name="sales_data",
        source_domain=ExecutionDomain.BROWSER,
        artifact_type="file_path",
        value="C:/Downloads/sales.csv",
        metadata={"rows": 120},
    )
    data = art.to_dict()
    restored = CrossEngineArtifact.from_dict(data)
    assert restored.artifact_id == "art_1"
    assert restored.name == "sales_data"
    assert restored.source_domain == ExecutionDomain.BROWSER
    assert restored.value == "C:/Downloads/sales.csv"
    assert restored.metadata["rows"] == 120


def test_unified_milestone_lifecycle():
    m = UnifiedMilestone(
        milestone_id="m_1",
        name="Fetch Document",
        description="Fetch document from web",
        domain=ExecutionDomain.BROWSER,
    )
    assert m.status == MilestoneExecutionStatus.PENDING
    m.mark_in_progress()
    assert m.status == MilestoneExecutionStatus.IN_PROGRESS
    assert m.started_at is not None
    m.mark_completed()
    assert m.status == MilestoneExecutionStatus.COMPLETED
    assert m.completed_at is not None

    m2 = UnifiedMilestone(
        milestone_id="m_2",
        name="Save File",
        description="Save file locally",
        domain=ExecutionDomain.DESKTOP,
    )
    m2.mark_failed("Permission denied")
    assert m2.status == MilestoneExecutionStatus.FAILED
    assert m2.error_reason == "Permission denied"


def test_unified_task_contract_dag():
    contract = UnifiedTaskContract(
        task_id="task_dag_1",
        objective="Cross-modal workflow",
        primary_domain=ExecutionDomain.CROSS_MODAL,
    )

    m1 = UnifiedMilestone(
        milestone_id="m1",
        name="Web Download",
        description="Download file",
        domain=ExecutionDomain.BROWSER,
        produced_artifacts=["data_csv"],
    )
    m2 = UnifiedMilestone(
        milestone_id="m2",
        name="Excel Import",
        description="Import into Excel",
        domain=ExecutionDomain.DESKTOP,
        depends_on=["m1"],
        required_artifacts=["data_csv"],
    )
    contract.add_milestone(m1)
    contract.add_milestone(m2)

    # Initial runnable milestones
    runnable = contract.get_runnable_milestones()
    assert len(runnable) == 1
    assert runnable[0].milestone_id == "m1"

    # Simulate m1 completion without artifact registration
    m1.mark_completed()
    # Still not runnable because required artifact 'data_csv' is not registered
    assert len(contract.get_runnable_milestones()) == 0

    # Register artifact
    art = CrossEngineArtifact(
        artifact_id="art_csv",
        name="data_csv",
        source_domain=ExecutionDomain.BROWSER,
        artifact_type="file_path",
        value="/tmp/data.csv",
    )
    contract.register_artifact(art)

    # Now m2 is runnable
    runnable = contract.get_runnable_milestones()
    assert len(runnable) == 1
    assert runnable[0].milestone_id == "m2"

    # Complete m2
    m2.mark_completed()
    assert contract.is_complete() is True
    assert contract.has_failure() is False


def test_cross_engine_evidence_bus():
    bus = CrossEngineEvidenceBus()
    received = []

    def on_artifact(task_id: str, art: CrossEngineArtifact):
        received.append((task_id, art.name, art.value))

    bus.subscribe(on_artifact)

    art = CrossEngineArtifact(
        artifact_id="art_token",
        name="auth_token",
        source_domain=ExecutionDomain.BROWSER,
        artifact_type="credential",
        value="bearer_xyz_123",
    )
    bus.publish_artifact("task_99", art)

    assert len(received) == 1
    assert received[0] == ("task_99", "auth_token", "bearer_xyz_123")

    stored = bus.get_artifact("task_99", "auth_token")
    assert stored is not None
    assert stored.value == "bearer_xyz_123"


def test_cross_engine_orchestrator():
    orchestrator = CrossEngineOrchestrator()
    contract = orchestrator.compile_contract(
        "Download quarterly forecast from https://reports.corp.com and process in Excel",
        task_id="task_q4",
    )

    assert contract.primary_domain == ExecutionDomain.CROSS_MODAL
    assert len(contract.milestones) == 3
    assert contract.milestones[0].domain == ExecutionDomain.BROWSER
    assert contract.milestones[1].domain == ExecutionDomain.DESKTOP
    assert contract.milestones[2].domain == ExecutionDomain.CROSS_MODAL

    # Sync browser fact
    fact_art = orchestrator.sync_browser_evidence_to_contract(
        contract, "report_id", "Q4-2026-FINAL"
    )
    assert "report_id" in contract.artifacts
    assert contract.artifacts["report_id"].value == "Q4-2026-FINAL"

    # Sync desktop file
    file_art = orchestrator.sync_desktop_file_to_contract(
        contract, "final_summary_pdf", "C:/Users/Reports/Summary.pdf"
    )
    assert "final_summary_pdf" in contract.artifacts
    assert contract.artifacts["final_summary_pdf"].value == "C:/Users/Reports/Summary.pdf"

    # Crash recovery check
    contract.milestones[0].mark_completed()
    reconciled = orchestrator.reconcile_on_crash(contract)
    assert reconciled["task_id"] == "task_q4"
    assert contract.milestones[0].milestone_id in reconciled["recovered_milestones"]
    assert reconciled["is_complete"] is False


def test_unified_human_takeover_guard():
    # By default in test environment, human is not in control
    assert UnifiedHumanTakeoverGuard.is_human_in_control() is False
    # Calling assert_may_act should not raise
    UnifiedHumanTakeoverGuard.assert_may_act()
