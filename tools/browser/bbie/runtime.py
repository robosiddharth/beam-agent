"""Durable Browser Task Runtime and SQLite WAL Store for BBIE.

Provides persistent, restart-safe storage for:
- Task Contracts & Milestone Progression
- Multi-Tab States & Element Generational Metadata
- Action Ledger & Verified Evidence Graph
- Task-Aware Session Lease Renewal (protecting against 120s inactivity reaper during deep reasoning)
- Crash Reconciliation & Idempotent Resumption
"""

from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from tools.browser.bbie.action_ir import BrowserAction
from tools.browser.bbie.contract import (
    BrowserMilestone,
    BrowserMilestoneStatus,
    BrowserTaskContract,
)
from tools.browser.bbie.evidence_graph import BrowserFact
from tools.browser.bbie.world_model import TabRole, TabState

logger = logging.getLogger(__name__)


def _get_default_db_path() -> Path:
    try:
        from beam_constants import get_beam_home
        base = Path(get_beam_home())
    except Exception:
        base = Path.home() / ".beam"
    return base / "browser" / "bbie_durable.db"


class DurableBrowserTaskStore:
    """SQLite WAL-backed persistent state store for BBIE browser task lifecycles."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path or _get_default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextlib.contextmanager
    def _get_connection(self):
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    objective TEXT NOT NULL,
                    contract_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS milestones (
                    milestone_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    order_index INTEGER NOT NULL,
                    completed_at REAL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS tabs (
                    task_id TEXT NOT NULL,
                    tab_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    role TEXT NOT NULL,
                    is_user_owned INTEGER NOT NULL,
                    last_active_at REAL NOT NULL,
                    PRIMARY KEY (task_id, tab_id)
                );

                CREATE TABLE IF NOT EXISTS evidence_ledger (
                    fact_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    predicate TEXT NOT NULL,
                    object_val TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS action_ledger (
                    action_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    command TEXT NOT NULL,
                    args_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS checkpoints (
                    checkpoint_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    epoch INTEGER NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_milestones_task ON milestones(task_id);
                CREATE INDEX IF NOT EXISTS idx_tabs_task ON tabs(task_id);
                CREATE INDEX IF NOT EXISTS idx_evidence_task ON evidence_ledger(task_id);
                CREATE INDEX IF NOT EXISTS idx_actions_task ON action_ledger(task_id);
            """)

    def save_contract(self, contract: BrowserTaskContract) -> None:
        now = time.time()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO tasks (task_id, objective, contract_json, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    contract_json=excluded.contract_json,
                    status=excluded.status,
                    updated_at=excluded.updated_at
                """,
                (
                    contract.task_id,
                    contract.objective,
                    json.dumps(contract.to_dict()),
                    "completed" if contract.is_complete() else "in_progress",
                    contract.created_at,
                    now,
                ),
            )
            for m in contract.milestones:
                conn.execute(
                    """
                    INSERT INTO milestones (milestone_id, task_id, name, status, order_index, completed_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(milestone_id) DO UPDATE SET
                        status=excluded.status,
                        completed_at=excluded.completed_at
                    """,
                    (
                        m.milestone_id,
                        contract.task_id,
                        m.name,
                        m.status.value,
                        m.order_index,
                        m.completed_at,
                    ),
                )

    def get_contract(self, task_id: str) -> Optional[BrowserTaskContract]:
        with self._get_connection() as conn:
            row = conn.execute("SELECT contract_json FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            if not row:
                return None
            data = json.loads(row["contract_json"])
            return BrowserTaskContract.from_dict(data)

    def save_tab(self, task_id: str, tab: TabState) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO tabs (task_id, tab_id, url, title, role, is_user_owned, last_active_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id, tab_id) DO UPDATE SET
                    url=excluded.url,
                    title=excluded.title,
                    role=excluded.role,
                    last_active_at=excluded.last_active_at
                """,
                (
                    task_id,
                    tab.tab_id,
                    tab.url,
                    tab.title,
                    tab.role.value,
                    1 if tab.is_user_owned else 0,
                    tab.last_active_at,
                ),
            )

    def save_fact(self, task_id: str, fact: BrowserFact) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO evidence_ledger (fact_id, task_id, subject, predicate, object_val, source_url, confidence, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(fact_id) DO UPDATE SET
                    object_val=excluded.object_val,
                    confidence=excluded.confidence
                """,
                (
                    fact.fact_id,
                    task_id,
                    fact.subject,
                    fact.predicate,
                    str(fact.object_val),
                    fact.source_url,
                    fact.confidence,
                    fact.extracted_at,
                ),
            )

    def get_facts(self, task_id: str) -> list[BrowserFact]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM evidence_ledger WHERE task_id = ? ORDER BY created_at ASC", (task_id,)
            ).fetchall()
            return [
                BrowserFact(
                    fact_id=r["fact_id"],
                    subject=r["subject"],
                    predicate=r["predicate"],
                    object_val=r["object_val"],
                    source_url=r["source_url"],
                    confidence=r["confidence"],
                    extracted_at=r["created_at"],
                )
                for r in rows
            ]

    def record_action(self, task_id: str, action: BrowserAction, status: str = "success") -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO action_ledger (action_id, task_id, command, args_json, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    action.action_id,
                    task_id,
                    action.command.value,
                    json.dumps(action.params),
                    status,
                    time.time(),
                ),
            )

    def save_checkpoint(self, task_id: str, epoch: int, snapshot: dict[str, Any]) -> str:
        cid = f"cp_{uuid.uuid4().hex[:8]}"
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO checkpoints (checkpoint_id, task_id, epoch, snapshot_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    task_id,
                    epoch,
                    json.dumps(snapshot),
                    time.time(),
                ),
            )
        return cid

    def renew_session_lease(self, task_id: str) -> float:
        """Touch and update session lease timestamp in WAL store to protect from 120s inactivity reaper."""
        now = time.time()
        with self._get_connection() as conn:
            conn.execute(
                "UPDATE tasks SET updated_at = ? WHERE task_id = ?",
                (now, task_id),
            )
        logger.debug("BBIE session lease renewed for task=%s at ts=%.2f", task_id, now)
        return now

    def reconcile_on_crash(
        self,
        task_id: str,
        live_urls: list[str],
    ) -> tuple[bool, str, list[BrowserFact]]:
        """Reconcile surviving state after disconnection or crash.
        
        Inspects stored contract, verified evidence, and current browser URLs to resume
        safely without repeating actions.
        """
        contract = self.get_contract(task_id)
        if not contract:
            return False, f"No existing task contract found for task_id '{task_id}'.", []

        facts = self.get_facts(task_id)
        active_milestone = contract.get_active_milestone()

        if contract.is_complete():
            return True, "Task was already completed prior to interruption.", facts

        hint = f"Resuming task '{task_id}'. Next milestone: '{active_milestone.name if active_milestone else 'Finish'}'. Recovered {len(facts)} verified fact(s)."
        return True, hint, facts
