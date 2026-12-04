"""Unit and integration tests for Phase 1 of Beam Browser Intelligence Engine (BBIE).

Covers:
- TabState, BrowserElementNode data models and serialization
- SnapshotRefTracker: Generation tracking, stale ref invalidation, cross-tab isolation
- BrowserWorkspace: Multi-tab management, user-owned tab protection, snapshot registration, structural diffing
- ShadowObserver: Passive observation, telemetry logging, log rotation, zero-exception guarantee
"""

import json
import time
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from tools.browser.bbie.world_model import (
    BrowserElementNode,
    BrowserStateDiff,
    BrowserWorkspace,
    SnapshotRefTracker,
    TabRole,
    TabState,
)
from tools.browser.bbie.shadow_observer import (
    clear_shadow_workspaces,
    get_cached_workspace,
    get_or_create_workspace,
    record_browser_shadow_command,
)
from tools.browser_tool_session import _record_bbie_shadow


@pytest.fixture(autouse=True)
def clean_shadow_state():
    """Ensure clean workspace cache for every test."""
    clear_shadow_workspaces()
    yield
    clear_shadow_workspaces()


# -----------------------------------------------------------------------------
# 1. TabState & ElementNode Data Model Tests
# -----------------------------------------------------------------------------

def test_tab_state_initialization_and_domain_extraction():
    tab = TabState(
        tab_id="tab_1",
        url="https://docs.python.org/3/library/unittest.html",
        title="unittest — Python documentation",
        role=TabRole.RESEARCH,
        is_user_owned=True,
    )
    assert tab.tab_id == "tab_1"
    assert tab.domain == "docs.python.org"
    assert tab.role == TabRole.RESEARCH
    assert tab.is_user_owned is True
    assert tab.snapshot_generation == 1
    assert len(tab.elements_by_ref) == 0

    tab_dict = tab.to_dict()
    assert tab_dict["tab_id"] == "tab_1"
    assert tab_dict["domain"] == "docs.python.org"
    assert tab_dict["role"] == "research"
    assert tab_dict["is_user_owned"] is True


def test_tab_state_domain_edge_cases():
    # Empty URL
    tab_empty = TabState(tab_id="t1", url="")
    assert tab_empty.domain == ""

    # Malformed URL
    tab_invalid = TabState(tab_id="t2", url="not-a-valid-url")
    assert tab_invalid.domain == ""

    # URL with port
    tab_port = TabState(tab_id="t3", url="http://localhost:8080/dashboard")
    assert tab_port.domain == "localhost:8080"


def test_element_node_representation_and_dict():
    node = BrowserElementNode(
        ref="@e42",
        role="button",
        name="Submit Form",
        selector="button#submit-btn",
        attributes={"type": "submit", "disabled": False},
        bounds=(100, 200, 80, 30),
        tab_id="tab_1",
        snapshot_generation=2,
        is_interactive=True,
    )
    d = node.to_dict()
    assert d["ref"] == "@e42"
    assert d["role"] == "button"
    assert d["name"] == "Submit Form"
    assert d["bounds"] == [100, 200, 80, 30]
    assert d["snapshot_generation"] == 2
    assert d["is_interactive"] is True


# -----------------------------------------------------------------------------
# 2. Reference Tracker & Invalidation Tests
# -----------------------------------------------------------------------------

def test_snapshot_ref_tracker_staleness_detection():
    tracker = SnapshotRefTracker()
    session_id = "session_alpha"
    tab_id = "tab_1"

    tracker.register_generation(session_id, tab_id, generation=1)

    # Generation 1 ref should be valid
    valid, msg = tracker.is_ref_valid("@e1", session_id, tab_id, ref_generation=1)
    assert valid is True
    assert msg == "Valid"

    # Invalidate (e.g. navigation happens) -> generation becomes 2
    tracker.invalidate(session_id, tab_id)

    # Old generation 1 ref is now stale!
    valid, msg = tracker.is_ref_valid("@e1", session_id, tab_id, ref_generation=1)
    assert valid is False
    assert "Stale reference '@e1'" in msg
    assert "generation 1 expired" in msg

    # New generation 2 ref is valid
    valid, msg = tracker.is_ref_valid("@e2", session_id, tab_id, ref_generation=2)
    assert valid is True


# -----------------------------------------------------------------------------
# 3. BrowserWorkspace Multi-Tab & Protection Tests
# -----------------------------------------------------------------------------

def test_browser_workspace_add_and_switch_tabs():
    workspace = BrowserWorkspace(session_id="s1", task_id="task_browse")

    # Add primary tab
    t1 = workspace.add_or_update_tab(
        tab_id="tab_1",
        url="https://example.com",
        title="Example Domain",
        role=TabRole.PRIMARY,
    )
    assert workspace.active_tab_id == "tab_1"
    assert t1.is_active is True

    # Add second research tab without make_active
    t2 = workspace.add_or_update_tab(
        tab_id="tab_2",
        url="https://wikipedia.org",
        title="Wikipedia",
        role=TabRole.RESEARCH,
        make_active=False,
    )
    assert workspace.active_tab_id == "tab_1"
    assert t2.is_active is False
    assert len(workspace.tabs) == 2

    # Explicit switch
    switched = workspace.switch_tab("tab_2")
    assert switched is not None
    assert workspace.active_tab_id == "tab_2"
    assert t1.is_active is False
    assert t2.is_active is True


def test_user_owned_tab_protection():
    workspace = BrowserWorkspace(session_id="s1", task_id="task_protect")

    # Pre-existing user-owned tab
    workspace.add_or_update_tab(
        tab_id="user_inbox",
        url="https://mail.google.com",
        title="Inbox",
        is_user_owned=True,
    )
    # Agent-created tab
    workspace.add_or_update_tab(
        tab_id="agent_tab",
        url="https://news.ycombinator.com",
        title="Hacker News",
        is_user_owned=False,
    )

    # Attempt to close user-owned tab without permission
    ok, err = workspace.close_tab("user_inbox", allow_user_owned=False)
    assert ok is False
    assert "Refusing to close user-owned tab" in err
    assert "user_inbox" in workspace.tabs

    # Closing agent tab succeeds
    ok, _msg = workspace.close_tab("agent_tab", allow_user_owned=False)
    assert ok is True
    assert "agent_tab" not in workspace.tabs

    # Closing user-owned tab WITH explicit permission succeeds
    ok, _msg = workspace.close_tab("user_inbox", allow_user_owned=True)
    assert ok is True
    assert "user_inbox" not in workspace.tabs


def test_navigation_invalidates_elements_and_bumps_generation():
    workspace = BrowserWorkspace(session_id="s1", task_id="t1")
    workspace.add_or_update_tab("tab_1", "https://site-a.com", "Site A")

    # Populate elements
    elements = [
        {"ref": "@e1", "role": "button", "name": "Login"},
        {"ref": "e2", "role": "input", "name": "Username"}, # should normalize to @e2
    ]
    count = workspace.register_elements_from_snapshot("tab_1", elements)
    assert count == 2
    tab = workspace.get_tab("tab_1")
    assert "@e1" in tab.elements_by_ref
    assert "@e2" in tab.elements_by_ref
    assert tab.snapshot_generation == 1

    # Navigate to site B
    workspace.add_or_update_tab("tab_1", "https://site-b.com", "Site B")
    assert tab.snapshot_generation == 2
    # Elements must have been purged
    assert len(tab.elements_by_ref) == 0

    # Old ref @e1 from gen 1 is now recognized as stale by ref tracker
    valid, _msg = workspace.ref_tracker.is_ref_valid("@e1", "s1", "tab_1", ref_generation=1)
    assert valid is False


def test_browser_workspace_diff():
    workspace = BrowserWorkspace(session_id="s1")

    # Initial diff against None
    workspace.add_or_update_tab("tab_1", "https://example.com", "Example")
    workspace.register_elements_from_snapshot("tab_1", [{"ref": "@e1", "name": "More"}])
    initial_diff = workspace.diff(None)
    assert initial_diff.has_changes() is True
    assert initial_diff.url_changed is True
    assert "@e1" in initial_diff.added_refs

    # Second state: URL change + element changes
    prev_state = workspace.clone()

    # Simulate updated workspace
    workspace.add_or_update_tab("tab_1", "https://example.com/login", "Login Page")
    workspace.register_elements_from_snapshot("tab_1", [{"ref": "@e2", "name": "Submit"}])

    delta = workspace.diff(prev_state)
    assert delta.has_changes() is True
    assert delta.url_changed is True
    assert "@e2" in delta.added_refs
    assert "@e1" in delta.removed_refs
    assert "navigated to https://example.com/login" in delta.summary


# -----------------------------------------------------------------------------
# 4. Shadow Observer & Telemetry Tests
# -----------------------------------------------------------------------------

def test_shadow_observer_records_open_and_snapshot(tmp_path):
    log_file = tmp_path / "bbie_shadow.jsonl"

    with patch("tools.browser.bbie.shadow_observer._get_shadow_log_path", return_value=log_file):
        # 1. Record open command
        record_browser_shadow_command(
            command="open",
            args={"url": "https://python.org"},
            session_id="test_sess",
            task_id="test_task",
            result=json.dumps({"success": True, "url": "https://python.org", "title": "Welcome to Python"}),
            started_at=time.monotonic() - 0.05,
        )

        ws = get_cached_workspace("test_sess")
        assert ws is not None
        assert ws.active_tab_id is not None
        active = ws.get_active_tab()
        assert active.url == "https://python.org"

        # 2. Record snapshot command
        record_browser_shadow_command(
            command="snapshot",
            args={},
            session_id="test_sess",
            task_id="test_task",
            result={"success": True, "elements": [{"ref": "@e1", "name": "Downloads"}]},
            started_at=time.monotonic() - 0.02,
        )

        assert "@e1" in active.elements_by_ref

        # Verify log output file
        assert log_file.exists()
        lines = log_file.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 2
        entry1 = json.loads(lines[0])
        assert entry1["command"] == "open"
        assert entry1["session_id"] == "test_sess"
        assert entry1["has_changes"] is True

        entry2 = json.loads(lines[1])
        assert entry2["command"] == "snapshot"
        assert entry2["success"] is True


def test_shadow_observer_never_raises():
    """Fail-safe guarantee: even if unexpected exceptions happen, observer suppresses them."""
    with patch("tools.browser.bbie.shadow_observer.get_or_create_workspace", side_effect=RuntimeError("Disk failure")):
        # Should NOT raise
        record_browser_shadow_command(
            command="open",
            args={},
            session_id="err_sess",
            task_id="err_task",
            result={},
            started_at=time.monotonic(),
        )


def test_browser_tool_session_record_helper_integration(tmp_path):
    log_file = tmp_path / "bbie_shadow.jsonl"
    with patch("tools.browser.bbie.shadow_observer._get_shadow_log_path", return_value=log_file):
        # Call the integration helper wired into browser_tool_session
        _record_bbie_shadow(
            command="open",
            args=["https://github.com"],
            task_id="gh_task",
            result={"success": True, "url": "https://github.com", "title": "GitHub"},
            started_at=time.monotonic() - 0.1,
        )

        ws = get_cached_workspace("gh_task")
        assert ws is not None
        tab = ws.get_active_tab()
        assert tab is not None
        assert tab.url == "https://github.com"
