"""Unit and integration tests for Phase 9 of Beam Browser Intelligence Engine (BBIE).

Covers:
- Task Contract & Intent Compilation (BrowserTaskContract, BrowserMilestone)
- Hierarchical Task Planner (DAG milestone decomposition)
- SQLite WAL Durable Task Store (tasks, milestones, tabs, evidence_ledger, action_ledger, checkpoints)
- Task-Aware Session Lease Renewal (protecting against 120s inactivity reaper)
- Crash Reconciliation & Idempotent Resumption
"""

import time
from pathlib import Path
import pytest

from tools.browser.bbie.action_ir import BrowserAction, BrowserCommandType
from tools.browser.bbie.contract import (
    BrowserMilestone,
    BrowserMilestoneStatus,
    BrowserTaskContract,
    HierarchicalBrowserPlanner,
)
from tools.browser.bbie.evidence_graph import BrowserFact
from tools.browser.bbie.runtime import DurableBrowserTaskStore
from tools.browser.bbie.world_model import TabRole, TabState


# -----------------------------------------------------------------------------
# 1. Contract & Planner Tests
# -----------------------------------------------------------------------------

def test_contract_domain_filtering_and_milestones():
    m1 = BrowserMilestone(milestone_id="m1", name="Nav", description="Navigate", order_index=1)
    m2 = BrowserMilestone(milestone_id="m2", name="Extract", description="Extract data", order_index=2)

    contract = BrowserTaskContract(
        task_id="task_100",
        objective="Find product pricing",
        raw_prompt="Find product pricing on amazon.com",
        allowed_domains=["amazon.com"],
        milestones=[m1, m2],
    )

    # Domain checking
    assert contract.is_domain_allowed("https://www.amazon.com/dp/B123") is True
    assert contract.is_domain_allowed("amazon.com") is True
    assert contract.is_domain_allowed("https://ebay.com/itm/456") is False

    # Milestone progression
    active = contract.get_active_milestone()
    assert active is not None
    assert active.milestone_id == "m1"
    assert contract.is_complete() is False

    # Complete m1 -> active moves to m2
    assert contract.mark_milestone_completed("m1") is True
    active_next = contract.get_active_milestone()
    assert active_next.milestone_id == "m2"

    # Complete m2 -> contract is complete!
    assert contract.mark_milestone_completed("m2") is True
    assert contract.is_complete() is True


def test_planner_decomposes_comparison_prompts():
    prompt = "Compare prices for Sony XM5 headphones across Amazon and BestBuy"
    contract = HierarchicalBrowserPlanner.compile_contract(
        task_id="task_comp",
        prompt=prompt,
        allowed_domains=["amazon.com", "bestbuy.com"],
        max_tabs=3,
    )
    assert len(contract.milestones) == 3
    assert contract.milestones[0].name.startswith("Source 1")
    assert contract.milestones[1].name.startswith("Source 2")
    assert "Synthesis" in contract.milestones[2].name
    assert contract.max_tabs == 3


def test_planner_decomposes_lookup_prompts():
    prompt = "Find the shipping policy and return window on Target"
    contract = HierarchicalBrowserPlanner.compile_contract(
        task_id="task_lookup",
        prompt=prompt,
    )
    assert len(contract.milestones) == 3
    assert contract.milestones[0].name.startswith("Navigate")
    assert contract.milestones[1].name.startswith("Locate")
    assert contract.milestones[2].name.startswith("Extract")


# -----------------------------------------------------------------------------
# 2. SQLite WAL Durable Store Tests
# -----------------------------------------------------------------------------

def test_durable_store_contracts_and_milestones(tmp_path):
    db_file = tmp_path / "bbie_durable_test.db"
    store = DurableBrowserTaskStore(db_path=db_file)

    contract = HierarchicalBrowserPlanner.compile_contract(
        task_id="task_sqlite_1",
        prompt="Search for docs on Python",
    )
    store.save_contract(contract)

    # Reload from SQLite
    loaded = store.get_contract("task_sqlite_1")
    assert loaded is not None
    assert loaded.task_id == "task_sqlite_1"
    assert len(loaded.milestones) == len(contract.milestones)
    assert loaded.objective == contract.objective


def test_durable_store_tabs_and_evidence(tmp_path):
    db_file = tmp_path / "bbie_durable_test.db"
    store = DurableBrowserTaskStore(db_path=db_file)

    # Save tab
    tab = TabState(tab_id="tab_1", url="https://example.com/checkout", title="Checkout", is_user_owned=False)
    store.save_tab("task_2", tab)

    # Save evidence fact
    fact = BrowserFact(
        subject="Item",
        predicate="price",
        object_val="$49.99",
        source_url="https://example.com/item",
        confidence=0.99,
    )
    store.save_fact("task_2", fact)

    # Retrieve facts
    facts = store.get_facts("task_2")
    assert len(facts) == 1
    assert facts[0].subject == "Item"
    assert facts[0].object_val == "$49.99"
    assert facts[0].confidence == 0.99


def test_durable_store_action_ledger_and_checkpoints(tmp_path):
    db_file = tmp_path / "bbie_durable_test.db"
    store = DurableBrowserTaskStore(db_path=db_file)

    # Record action
    action = BrowserAction(
        command=BrowserCommandType.CLICK,
        target_ref="@e1",
        params={"button": "left"},
    )
    store.record_action("task_3", action, status="success")

    # Save checkpoint
    cp_id = store.save_checkpoint("task_3", epoch=1, snapshot={"tabs_count": 2})
    assert cp_id.startswith("cp_")


# -----------------------------------------------------------------------------
# 3. Session Lease Renewal & Crash Reconciliation Tests
# -----------------------------------------------------------------------------

def test_session_lease_renewal(tmp_path):
    db_file = tmp_path / "bbie_durable_test.db"
    store = DurableBrowserTaskStore(db_path=db_file)

    contract = BrowserTaskContract(task_id="task_lease", objective="Keep alive", raw_prompt="Keep alive")
    store.save_contract(contract)

    # Renew lease
    renewed_ts = store.renew_session_lease("task_lease")
    assert renewed_ts > 0


def test_crash_reconciliation(tmp_path):
    db_file = tmp_path / "bbie_durable_test.db"
    store = DurableBrowserTaskStore(db_path=db_file)

    contract = HierarchicalBrowserPlanner.compile_contract(
        task_id="task_crash",
        prompt="Find and compare laptop prices",
    )
    # Mark first milestone complete
    contract.mark_milestone_completed(contract.milestones[0].milestone_id)
    store.save_contract(contract)

    # Add verified fact
    fact = BrowserFact(
        subject="Laptop X", predicate="price", object_val="$899", source_url="https://store.com"
    )
    store.save_fact("task_crash", fact)

    # Reconcile on crash
    can_resume, hint, recovered_facts = store.reconcile_on_crash(
        task_id="task_crash",
        live_urls=["https://store.com"],
    )
    assert can_resume is True
    assert "Resuming task 'task_crash'" in hint
    assert len(recovered_facts) == 1
    assert recovered_facts[0].object_val == "$899"
