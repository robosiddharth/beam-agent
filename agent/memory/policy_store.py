"""
Beam Execution Policy Store & Workflow Memory
Records trajectories and compiles proven execution routes to achieve zero-token repeatability.
"""

import json
import os
import sqlite3
import time
from typing import Dict, List, Optional
from pydantic import BaseModel

from agent.dsl.schema import ExecutionPlan, UniversalStep


class PolicyRecord(BaseModel):
    id: str
    goal_pattern: str
    app_context: str
    success_count: int = 1
    failure_count: int = 0
    avg_tokens_saved: int = 0
    avg_latency_ms: int = 0
    steps_json: str
    last_verified: int


class ExecutionPolicyStore:
    """Manages empirical execution policies in a persistent SQLite database."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or os.path.expanduser("~/.beam/policy_memory.db")
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS execution_policies (
                    id TEXT PRIMARY KEY,
                    goal_pattern TEXT NOT NULL,
                    app_context TEXT NOT NULL,
                    success_count INTEGER DEFAULT 1,
                    failure_count INTEGER DEFAULT 0,
                    avg_tokens_saved INTEGER DEFAULT 0,
                    avg_latency_ms INTEGER DEFAULT 0,
                    steps_json TEXT NOT NULL,
                    last_verified INTEGER NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_goal ON execution_policies(goal_pattern)")

    def find_proven_route(self, goal: str, app_context: str = "default") -> Optional[list[UniversalStep]]:
        """Finds an empirically successful deterministic route for the given goal."""
        normalized_goal = goal.strip().lower()
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT steps_json, success_count, failure_count 
                FROM execution_policies 
                WHERE goal_pattern = ? AND app_context = ?
                """,
                (normalized_goal, app_context),
            )
            row = cursor.fetchone()
            if not row:
                return None

            steps_json, success, failure = row
            total = success + failure
            # Only trust routes with >= 80% empirical success
            if total > 0 and (success / total) >= 0.8:
                raw_steps = json.loads(steps_json)
                return [UniversalStep.model_validate(s) for s in raw_steps]

        return None

    def record_trajectory(
        self,
        goal: str,
        steps: list[UniversalStep],
        success: bool,
        tokens_saved: int = 0,
        latency_ms: int = 0,
        app_context: str = "default",
    ) -> None:
        """Records an execution outcome to train and reinforce the policy store."""
        normalized_goal = goal.strip().lower()
        steps_json = json.dumps([s.model_dump() for s in steps])
        now = int(time.time() * 1000)
        policy_id = f"policy_{hash(normalized_goal + app_context) & 0xffffffff:08x}"

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT success_count, failure_count FROM execution_policies WHERE id = ?", (policy_id,))
            row = cursor.fetchone()

            if row:
                s_count, f_count = row
                if success:
                    s_count += 1
                else:
                    f_count += 1
                cursor.execute(
                    """
                    UPDATE execution_policies 
                    SET success_count = ?, failure_count = ?, steps_json = ?, last_verified = ?, avg_tokens_saved = ?
                    WHERE id = ?
                    """,
                    (s_count, f_count, steps_json, now, tokens_saved, policy_id),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO execution_policies 
                    (id, goal_pattern, app_context, success_count, failure_count, avg_tokens_saved, avg_latency_ms, steps_json, last_verified)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        policy_id,
                        normalized_goal,
                        app_context,
                        1 if success else 0,
                        0 if success else 1,
                        tokens_saved,
                        latency_ms,
                        steps_json,
                        now,
                    ),
                )
            conn.commit()
