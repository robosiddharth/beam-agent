"""
Beam Transaction Journal & Time Machine Engine
Enables pre-state snapshots, transactional undo, and whole-run rollbacks.
"""

import hashlib
import os
import shutil
import time
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from agent.dsl.schema import UniversalAction


class JournalEntry(BaseModel):
    id: str
    run_id: str
    step_id: str
    timestamp: int
    target: str
    action_type: str
    pre_state_hash: Optional[str] = None
    backup_path: Optional[str] = None
    reversal_action: Optional[UniversalAction] = None
    applied: bool = False
    reverted: bool = False


class TransactionJournal:
    """Manages transactional checkpoints and rollbacks across files and runtime."""

    def __init__(self, journal_root: Optional[str] = None):
        self.journal_root = journal_root or os.path.expanduser("~/.beam/journal")
        os.makedirs(self.journal_root, exist_ok=True)
        self.entries: List[JournalEntry] = []

    def _file_hash(self, path: str) -> Optional[str]:
        if not os.path.exists(path) or os.path.isdir(path):
            return None
        hasher = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        return hasher.hexdigest()

    def snapshot_file(self, run_id: str, step_id: str, file_path: str, reversal: Optional[UniversalAction] = None) -> JournalEntry:
        """Captures a pre-action snapshot of a file before modification or deletion."""
        run_backup_dir = os.path.join(self.journal_root, run_id)
        os.makedirs(run_backup_dir, exist_ok=True)

        backup_file = None
        orig_hash = None

        if os.path.exists(file_path) and os.path.isfile(file_path):
            orig_hash = self._file_hash(file_path)
            safe_filename = hashlib.md5(file_path.encode()).hexdigest() + "_" + os.path.basename(file_path)
            backup_file = os.path.join(run_backup_dir, safe_filename)
            shutil.copy2(file_path, backup_file)

        entry = JournalEntry(
            id=f"entry_{hashlib.md5(f'{run_id}_{step_id}'.encode()).hexdigest()[:8]}",
            run_id=run_id,
            step_id=step_id,
            timestamp=int(time.time() * 1000),
            target=file_path,
            action_type="file_mutation",
            pre_state_hash=orig_hash,
            backup_path=backup_file,
            reversal_action=reversal,
            applied=True,
        )
        self.entries.append(entry)
        return entry

    def rollback_entry(self, entry: JournalEntry) -> bool:
        """Rolls back a single journal entry to its pre-state snapshot."""
        if entry.reverted:
            return True

        # File rollback
        if entry.action_type == "file_mutation":
            if entry.backup_path and os.path.exists(entry.backup_path):
                # Restore original file
                os.makedirs(os.path.dirname(entry.target), exist_ok=True)
                shutil.copy2(entry.backup_path, entry.target)
                entry.reverted = True
                return True
            elif entry.pre_state_hash is None and os.path.exists(entry.target):
                # File was newly created by the step; delete it on rollback
                os.remove(entry.target)
                entry.reverted = True
                return True

        entry.reverted = True
        return True

    def rollback_run(self, run_id: str) -> int:
        """Rolls back all actions recorded for a given run in reverse chronological order."""
        reversed_count = 0
        run_entries = [e for e in self.entries if e.run_id == run_id and not e.reverted]
        for entry in reversed(run_entries):
            if self.rollback_entry(entry):
                reversed_count += 1
        return reversed_count
