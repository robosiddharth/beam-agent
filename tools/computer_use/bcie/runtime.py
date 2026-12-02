"""Durable Execution Runtime and SQLite WAL Store for BCIE.

Provides persistent, restart-safe storage for Task Contracts, Execution Checkpoints,
Action Ledgers, and Evidence Logs with side-effect reconciliation on interruptions.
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

from tools.computer_use.bcie.action_ir import BeamAction
from tools.computer_use.bcie.contract import CriterionStatus, TaskContract
from tools.computer_use.bcie.verification import EvidenceRecord, VerificationVerdict
from tools.computer_use.bcie.world_model import ComputerState

logger = logging.getLogger(__name__)


@dataclass
class CheckpointRecord:
    checkpoint_id: str
    task_id: str
    epoch: int
    trigger: str                           # milestone_completed, before_destructive, compaction, user_interruption
    verified_milestones: List[str]
    pending_actions: List[str]
    state_summary: Dict[str, Any]
    created_at: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "checkpoint_id": self.checkpoint_id,
            "task_id": self.task_id,
            "epoch": self.epoch,
            "trigger": self.trigger,
            "verified_milestones": self.verified_milestones,
            "pending_actions": self.pending_actions,
            "state_summary": self.state_summary,
            "created_at": self.created_at,
        }


@dataclass
class ReconciliationPlan:
    task_id: str
    can_resume: bool
    last_checkpoint_id: Optional[str]
    reconciled_action_id: Optional[str]
    side_effect_occurred: bool
    status: str                            # resumed_already_done, resumed_needs_retry, failed_unrecoverable
    next_step_hint: str
    unresolved_uncertainties: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "can_resume": self.can_resume,
            "last_checkpoint_id": self.last_checkpoint_id,
            "reconciled_action_id": self.reconciled_action_id,
            "side_effect_occurred": self.side_effect_occurred,
            "status": self.status,
            "next_step_hint": self.next_step_hint,
            "unresolved_uncertainties": self.unresolved_uncertainties,
        }


def _get_default_db_path() -> Path:
    try:
        from beam_constants import get_beam_home
        base = Path(get_beam_home())
    except Exception:
        base = Path.home() / ".beam"
    return base / "computer_use" / "bcie_durable.db"


class DurableTaskStore:
    """SQLite WAL-backed persistent state store for autonomous task lifecycles."""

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
                    goal TEXT NOT NULL,
                    raw_prompt TEXT NOT NULL,
                    status TEXT NOT NULL,
                    environment_json TEXT NOT NULL,
                    constraints_json TEXT NOT NULL,
                    criteria_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS checkpoints (
                    checkpoint_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    epoch INTEGER NOT NULL,
                    trigger TEXT NOT NULL,
                    verified_milestones_json TEXT NOT NULL,
                    pending_actions_json TEXT NOT NULL,
                    state_summary_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    FOREIGN KEY(task_id) REFERENCES tasks(task_id)
                );

                CREATE TABLE IF NOT EXISTS action_ledger (
                    action_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    epoch INTEGER NOT NULL,
                    operation TEXT NOT NULL,
                    target_json TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    status TEXT NOT NULL,
                    verification_json TEXT,
                    created_at REAL NOT NULL,
                    completed_at REAL
                );

                CREATE TABLE IF NOT EXISTS evidence_ledger (
                    evidence_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    action_id TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    source TEXT NOT NULL,
                    check_type TEXT NOT NULL,
                    passed INTEGER NOT NULL,
                    message TEXT NOT NULL,
                    details_json TEXT,
                    created_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_checkpoints_task ON checkpoints(task_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_action_ledger_task ON action_ledger(task_id, created_at DESC);
            """)

    def save_task(self, contract: TaskContract) -> None:
        """Persist or update a TaskContract."""
        now = time.time()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO tasks (
                    task_id, goal, raw_prompt, status, environment_json,
                    constraints_json, criteria_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    status=excluded.status,
                    criteria_json=excluded.criteria_json,
                    updated_at=excluded.updated_at
                """,
                (
                    contract.task_id,
                    contract.goal,
                    contract.raw_prompt,
                    contract.status,
                    json.dumps(contract.environment),
                    json.dumps([c.to_dict() for c in contract.constraints]),
                    json.dumps([c.to_dict() for c in contract.criteria]),
                    contract.created_at,
                    now,
                ),
            )

    def get_task(self, task_id: str) -> Optional[TaskContract]:
        """Load a TaskContract by ID."""
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            if not row:
                return None
            data = {
                "task_id": row["task_id"],
                "goal": row["goal"],
                "raw_prompt": row["raw_prompt"],
                "status": row["status"],
                "environment": json.loads(row["environment_json"]),
                "constraints": json.loads(row["constraints_json"]),
                "criteria": json.loads(row["criteria_json"]),
                "created_at": row["created_at"],
            }
            return TaskContract.from_dict(data)

    def create_checkpoint(
        self,
        task_id: str,
        *,
        epoch: int = 0,
        trigger: str = "milestone_completed",
        verified_milestones: Optional[List[str]] = None,
        pending_actions: Optional[List[str]] = None,
        state: Optional[ComputerState] = None,
    ) -> str:
        """Create a durable checkpoint snapshot."""
        cid = f"cp_{uuid.uuid4().hex[:12]}"
        now = time.time()
        v_list = verified_milestones or []
        p_list = pending_actions or []
        state_dict = state.to_dict() if state else {}

        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO checkpoints (
                    checkpoint_id, task_id, epoch, trigger,
                    verified_milestones_json, pending_actions_json,
                    state_summary_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    task_id,
                    epoch,
                    trigger,
                    json.dumps(v_list),
                    json.dumps(p_list),
                    json.dumps(state_dict),
                    now,
                ),
            )
        return cid

    def get_latest_checkpoint(self, task_id: str) -> Optional[CheckpointRecord]:
        """Retrieve the most recent checkpoint for a task."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM checkpoints WHERE task_id = ? ORDER BY created_at DESC LIMIT 1",
                (task_id,),
            ).fetchone()
            if not row:
                return None
            return CheckpointRecord(
                checkpoint_id=row["checkpoint_id"],
                task_id=row["task_id"],
                epoch=row["epoch"],
                trigger=row["trigger"],
                verified_milestones=json.loads(row["verified_milestones_json"]),
                pending_actions=json.loads(row["pending_actions_json"]),
                state_summary=json.loads(row["state_summary_json"]),
                created_at=row["created_at"],
            )

    def record_action_dispatch(self, action: BeamAction, status: str = "dispatched") -> None:
        """Log action dispatch into the action ledger."""
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO action_ledger (
                    action_id, task_id, session_id, epoch, operation,
                    target_json, arguments_json, idempotency_key, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(action_id) DO UPDATE SET status=excluded.status
                """,
                (
                    action.action_id,
                    action.task_id or "default_task",
                    action.session_id or "default_session",
                    action.epoch,
                    action.operation,
                    json.dumps(action.target),
                    json.dumps(action.arguments),
                    action.idempotency_key,
                    status,
                    time.time(),
                ),
            )

    def commit_action_result(
        self,
        action_id: str,
        status: str,
        verification: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Mark an action completed or failed in the ledger."""
        now = time.time()
        v_json = json.dumps(verification) if verification else None
        with self._get_connection() as conn:
            conn.execute(
                """
                UPDATE action_ledger
                SET status = ?, verification_json = ?, completed_at = ?
                WHERE action_id = ?
                """,
                (status, v_json, now, action_id),
            )

    def record_evidence(self, task_id: str, action_id: str, evidence: EvidenceRecord) -> None:
        """Append an atomic piece of verification evidence to the ledger."""
        eid = f"ev_{uuid.uuid4().hex[:12]}"
        now = time.time()
        details = {
            "observed": evidence.observed,
            "expected": evidence.expected,
        }
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO evidence_ledger (
                    evidence_id, task_id, action_id, tier, source,
                    check_type, passed, message, details_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eid,
                    task_id,
                    action_id,
                    evidence.tier.value,
                    evidence.source,
                    evidence.check_type,
                    1 if evidence.passed else 0,
                    evidence.message,
                    json.dumps(details),
                    now,
                ),
            )

    def reconcile_interrupted_task(
        self,
        task_id: str,
        current_world_state: Optional[ComputerState] = None,
    ) -> ReconciliationPlan:
        """Inspect interrupted execution, determine if side effects landed, and plan resumption."""
        cp = self.get_latest_checkpoint(task_id)
        if not cp:
            return ReconciliationPlan(
                task_id=task_id,
                can_resume=False,
                last_checkpoint_id=None,
                reconciled_action_id=None,
                side_effect_occurred=False,
                status="failed_unrecoverable",
                next_step_hint="No prior checkpoints found for task.",
            )

        # Check last uncompleted action in ledger
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM action_ledger WHERE task_id = ? AND status = 'dispatched' ORDER BY created_at DESC LIMIT 1",
                (task_id,),
            ).fetchone()

        if not row:
            # Clean interruption at a verified checkpoint
            return ReconciliationPlan(
                task_id=task_id,
                can_resume=True,
                last_checkpoint_id=cp.checkpoint_id,
                reconciled_action_id=None,
                side_effect_occurred=False,
                status="resumed_clean_boundary",
                next_step_hint=f"Resume from verified milestones: {cp.verified_milestones}",
            )

        # Dispatched action was interrupted before return
        last_action_id = row["action_id"]
        last_op = row["operation"]
        target = json.loads(row["target_json"])
        args = json.loads(row["arguments_json"])

        side_effect_occurred = False
        # If ground-truth file was created during save/export
        target_file = args.get("file_path") or target.get("file_path")
        if target_file and Path(str(target_file)).exists() and Path(str(target_file)).stat().st_size > 0:
            side_effect_occurred = True

        if side_effect_occurred:
            self.commit_action_result(last_action_id, "reconciled_success", {"side_effect": "file_verified_on_disk"})
            return ReconciliationPlan(
                task_id=task_id,
                can_resume=True,
                last_checkpoint_id=cp.checkpoint_id,
                reconciled_action_id=last_action_id,
                side_effect_occurred=True,
                status="resumed_already_done",
                next_step_hint=f"Action '{last_op}' side-effect verified on disk; skipping re-execution.",
            )

        # Side effect did not land; action can be safely retried
        return ReconciliationPlan(
            task_id=task_id,
            can_resume=True,
            last_checkpoint_id=cp.checkpoint_id,
            reconciled_action_id=last_action_id,
            side_effect_occurred=False,
            status="resumed_needs_retry",
            next_step_hint=f"Action '{last_op}' side-effects absent; safe to re-attempt using idempotency key.",
        )
