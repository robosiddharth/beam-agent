"""Regression tests for SessionDB vacuum locking, atomic deletes/FTS5 rollback, and TOCTOU guards."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

import pytest

from beam_state import SessionDB


def _open_db(tmp_path: Path) -> SessionDB:
    return SessionDB(db_path=tmp_path / "state.db")


class TestVacuumDeadlockAndTransactions:
    def test_vacuum_does_not_self_deadlock_when_wal_inactive(self, tmp_path: Path):
        db = _open_db(tmp_path)
        try:
            db.create_session("s1", "cli")
            db.append_message("s1", "user", "hello vacuum")
            # Force the fallback path where _read_ctx() re-acquires self._lock.
            db._wal_active = False
            db._db_file_application_id = 0

            finished = threading.Event()
            errors: list[BaseException] = []

            def _run() -> None:
                try:
                    db.vacuum()
                except BaseException as exc:  # pragma: no cover - surfaced below
                    errors.append(exc)
                finally:
                    finished.set()

            thread = threading.Thread(target=_run, daemon=True)
            thread.start()
            assert finished.wait(timeout=5.0), "vacuum() self-deadlocked on self._lock"
            assert not errors, f"vacuum() raised: {errors!r}"
        finally:
            db.close()

    def test_vacuum_repeated_calls_and_stray_transaction(self, tmp_path: Path):
        db = _open_db(tmp_path)
        try:
            db.create_session("s1", "cli")
            db.append_message("s1", "user", "first")

            # Simulate a leaked open transaction on the writer connection.
            with db._lock:
                db._conn.execute("BEGIN")
                assert db._conn.in_transaction

            db.vacuum()
            assert not db._conn.in_transaction
            db.vacuum()
            assert not db._conn.in_transaction
            assert db.get_session("s1") is not None
        finally:
            db.close()

    def test_optimize_vacuum_clears_stray_transaction(self, tmp_path: Path):
        db = _open_db(tmp_path)
        try:
            db.create_session("s1", "cli")
            with db._lock:
                db._conn.execute("BEGIN")
                assert db._conn.in_transaction

            assert db._optimize_vacuum() is True
            assert not db._conn.in_transaction
        finally:
            db.close()

    def test_optimize_fts_rolls_back_on_database_error(self, tmp_path: Path):
        db = _open_db(tmp_path)
        try:
            db.create_session("s1", "cli")
            db.append_message("s1", "user", "fts content")
            if not db._fts_enabled:
                pytest.skip("FTS5 not enabled in this SQLite build")

            class _FailingConn:
                def __init__(self, real: sqlite3.Connection) -> None:
                    self._real = real
                    self.in_transaction = False
                    self.rollbacks = 0

                def execute(self, sql: str, params=()):
                    if "VALUES('optimize')" in sql:
                        self.in_transaction = True
                        raise sqlite3.DatabaseError("simulated fts optimize failure")
                    return self._real.execute(sql, params)

                def rollback(self) -> None:
                    self.rollbacks += 1
                    self.in_transaction = False

            real_conn = db._conn
            fake_conn = _FailingConn(real_conn)
            db._conn = fake_conn  # type: ignore[assignment]
            try:
                assert db.optimize_fts() == 0
                assert fake_conn.rollbacks >= 1
                assert not fake_conn.in_transaction
            finally:
                db._conn = real_conn
        finally:
            db.close()


class TestAtomicDeleteAndFtsRollback:
    def test_delete_session_error_mid_operation_rolls_back_tables_and_fts(self, tmp_path: Path):
        db = _open_db(tmp_path)
        try:
            db.create_session("s-atomic", "cli")
            unique_token = "xylophone_atomic_rollback_98765"
            db.append_message("s-atomic", "user", f"hello {unique_token}")

            original = db._delete_unreferenced_system_prompts

            def _boom(conn) -> None:
                raise RuntimeError("simulated mid-delete failure")

            db._delete_unreferenced_system_prompts = _boom  # type: ignore[method-assign]
            try:
                with pytest.raises(RuntimeError, match="simulated mid-delete failure"):
                    db.delete_session("s-atomic")
            finally:
                db._delete_unreferenced_system_prompts = original  # type: ignore[method-assign]

            # Session row, message row, and FTS5 index entry must all still exist.
            assert db.get_session("s-atomic") is not None
            msgs = db.get_messages("s-atomic")
            assert len(msgs) == 1
            assert unique_token in msgs[0]["content"]
            if db._fts_enabled:
                rows = db._read_all(
                    "SELECT rowid FROM messages_fts WHERE messages_fts MATCH ?",
                    (unique_token,),
                )
                assert len(rows) == 1
                integrity = db._conn.execute(
                    "INSERT INTO messages_fts(messages_fts) VALUES('integrity-check')"
                )
                assert integrity is not None
        finally:
            db.close()

    def test_concurrent_delete_and_append_keep_fts_consistent(self, tmp_path: Path):
        db = _open_db(tmp_path)
        try:
            for i in range(10):
                sid = f"s-conc-{i}"
                db.create_session(sid, "cli")
                db.append_message(sid, "user", f"seed_{i}")

            errors: list[BaseException] = []

            def _deleter() -> None:
                try:
                    for i in range(10):
                        db.delete_session(f"s-conc-{i}")
                except BaseException as exc:
                    errors.append(exc)

            def _writer() -> None:
                try:
                    for i in range(10):
                        try:
                            db.append_message(f"s-conc-{i}", "user", f"late_{i}")
                        except sqlite3.IntegrityError:
                            # Expected when session row was already deleted (FK enforcement).
                            pass
                except BaseException as exc:
                    errors.append(exc)

            t1 = threading.Thread(target=_deleter)
            t2 = threading.Thread(target=_writer)
            t1.start()
            t2.start()
            t1.join(timeout=10.0)
            t2.join(timeout=10.0)
            assert not errors, f"concurrent delete/append failed: {errors!r}"
            # Zero orphaned messages without a parent session row.
            orphans = db._read_all(
                "SELECT COUNT(*) AS n FROM messages m "
                "WHERE NOT EXISTS (SELECT 1 FROM sessions s WHERE s.id = m.session_id)"
            )
            assert orphans[0]["n"] == 0
            if db._fts_enabled:
                db._conn.execute("INSERT INTO messages_fts(messages_fts) VALUES('integrity-check')")
        finally:
            db.close()


class TestToctouGuards:
    def test_unarchive_recoverable_session_is_atomic(self, tmp_path: Path):
        db = _open_db(tmp_path)
        try:
            db.create_session("s-rec", "cli")
            db.end_session("s-rec", "agent_close")
            db.set_session_archived("s-rec", True)
            assert db.unarchive_recoverable_session("s-rec") is True
            row = db.get_session("s-rec")
            assert row["archived"] == 0
            assert row["ended_at"] is None
            assert row["end_reason"] is None

            # Non-recoverable end_reason must remain archived and untouched.
            db.create_session("s-reset", "cli")
            db.end_session("s-reset", "session_reset")
            db.set_session_archived("s-reset", True)
            assert db.unarchive_recoverable_session("s-reset") is False
            row2 = db.get_session("s-reset")
            assert row2["archived"] == 1
            assert row2["end_reason"] == "session_reset"
        finally:
            db.close()

    def test_set_session_pinned_preserves_hidden_canonical_bot_chat(self, tmp_path: Path):
        db = _open_db(tmp_path)
        try:
            db.create_session("s-bot", "tui")
            db.set_session_title("s-bot", db.CANONICAL_BOT_CHAT_TITLE)
            db.set_session_hidden("s-bot", True)
            assert db.set_session_pinned("s-bot", True) is True
            row = db.get_session("s-bot")
            assert row["pinned"] == 1
            assert row["hidden"] == 1

            # Non-canonical hidden session is unhidden when pinned.
            db.create_session("s-norm", "tui")
            db.set_session_hidden("s-norm", True)
            assert db.set_session_pinned("s-norm", True) is True
            row2 = db.get_session("s-norm")
            assert row2["pinned"] == 1
            assert row2["hidden"] == 0
        finally:
            db.close()

    def test_prune_never_active_keyed_sessions_atomic_with_routing(self, tmp_path: Path):
        db = _open_db(tmp_path)
        try:
            old_ts = time.time() - 10 * 86400.0
            db.create_session("s-stale-key", "telegram", session_key="agent:main:stale")
            db.create_session("s-active-key", "telegram", session_key="agent:main:active")
            db.append_message("s-active-key", "user", "hi")
            with db._lock:
                db._conn.execute(
                    "UPDATE sessions SET started_at = ? WHERE id IN ('s-stale-key', 's-active-key')",
                    (old_ts,),
                )
                db._conn.execute(
                    "INSERT INTO gateway_routing (scope, session_key, entry_json, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    ("default", "agent:main:stale", '{"session_id": "s-stale-key"}', old_ts),
                )
                db._conn.execute(
                    "INSERT INTO gateway_routing (scope, session_key, entry_json, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    ("default", "agent:main:active", '{"session_id": "s-active-key"}', old_ts),
                )

            deleted, routing_deleted, skipped = db.prune_never_active_keyed_sessions(older_than_days=1)
            assert (deleted, routing_deleted, skipped) == (1, 1, 0)
            assert db.get_session("s-stale-key") is None
            assert db.get_session("s-active-key") is not None
            assert db.gateway_routing_entry_for_session("s-stale-key") is None
            assert db.gateway_routing_entry_for_session("s-active-key") is not None
        finally:
            db.close()

    def test_prune_never_active_keyed_sessions_rollback_keeps_routing(self, tmp_path: Path):
        db = _open_db(tmp_path)
        try:
            old_ts = time.time() - 10 * 86400.0
            db.create_session("s-rb", "telegram", session_key="agent:main:rb")
            with db._lock:
                db._conn.execute("UPDATE sessions SET started_at = ? WHERE id = 's-rb'", (old_ts,))
                db._conn.execute(
                    "INSERT INTO gateway_routing (scope, session_key, entry_json, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    ("default", "agent:main:rb", '{"session_id": "s-rb"}', old_ts),
                )

            original = db._delete_routing_entries_for_sessions_conn

            def _boom(conn, ids):
                raise RuntimeError("routing delete failed")

            db._delete_routing_entries_for_sessions_conn = _boom  # type: ignore[method-assign]
            try:
                with pytest.raises(RuntimeError, match="routing delete failed"):
                    db.prune_never_active_keyed_sessions(older_than_days=1)
            finally:
                db._delete_routing_entries_for_sessions_conn = original  # type: ignore[method-assign]

            # Because deletion and routing cleanup share one BEGIN IMMEDIATE, both rolled back.
            assert db.get_session("s-rb") is not None
            assert db.gateway_routing_entry_for_session("s-rb") is not None
        finally:
            db.close()
