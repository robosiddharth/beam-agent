"""E2E audit tests for BCIE/BBIE SQLite resource cleanup, CORS/WS origins, and startup latency."""

from __future__ import annotations

import gc
from pathlib import Path

from tools.browser.bbie.contract import BrowserMilestone, BrowserTaskContract
from tools.browser.bbie.runtime import DurableBrowserTaskStore
from tools.computer_use.bcie.contract import TaskContract
from tools.computer_use.bcie.runtime import DurableTaskStore


def test_bcie_store_closes_sqlite_connections_promptly(tmp_path: Path):
    """DurableTaskStore must close SQLite connections so temp DB files aren't locked on Windows."""
    db_path = tmp_path / "bcie.db"
    store = DurableTaskStore(db_path=db_path)
    contract = TaskContract(
        task_id="t_1",
        goal="test goal",
        raw_prompt="test prompt",
        environment=["windows"],
    )
    store.save_task(contract)
    loaded = store.get_task("t_1")
    assert loaded is not None and loaded.task_id == "t_1"

    # On Windows, unclosed sqlite3.Connection holds an open handle blocking unlink/rename.
    # Deliberately verify unlink works without forcing gc.collect() to prove deterministic close.
    db_path.unlink()


def test_bbie_store_closes_sqlite_connections_promptly(tmp_path: Path):
    """DurableBrowserTaskStore must close SQLite connections cleanly."""
    db_path = tmp_path / "bbie.db"
    store = DurableBrowserTaskStore(db_path=db_path)
    contract = BrowserTaskContract(
        task_id="bt_1",
        objective="open example.com",
        raw_prompt="open example.com",
        milestones=[BrowserMilestone(milestone_id="m1", name="load", description="load page", order_index=0)],
    )
    store.save_contract(contract)
    loaded = store.get_contract("bt_1")
    assert loaded is not None and loaded.task_id == "bt_1"

    db_path.unlink()
    gc.collect()


def test_beam_cli_config_imports_fast_without_git_storm():
    """Importing beam_cli.config in a fresh subprocess must complete quickly (<3s)."""
    import subprocess
    import sys
    import time

    repo_root = Path(__file__).resolve().parents[2]
    start = time.perf_counter()
    res = subprocess.run(
        [sys.executable, "-c", "import beam_cli.config"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    elapsed = time.perf_counter() - start
    assert res.returncode == 0, f"beam_cli.config import failed: {res.stderr}"
    assert elapsed < 3.0, f"beam_cli.config import took {elapsed:.2f}s (expected < 3.0s)"


def test_cors_allows_packaged_null_origin():
    """Packaged Electron file:// renderer sends Origin: null; CORS must allow it."""
    from fastapi.testclient import TestClient
    from beam_cli.web_server import app

    client = TestClient(app)
    resp = client.options(
        "/api/health",
        headers={
            "Origin": "null",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code in (200, 204)
    assert resp.headers.get("access-control-allow-origin") == "null", (
        f"Expected access-control-allow-origin: null, got {resp.headers.get('access-control-allow-origin')!r}"
    )
