"""Regression tests for schema/FTS migration atomicity and lock/lease races."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

import pytest

from beam_state import SessionDB
from beam_state_common import FTS_SQL, SCHEMA_VERSION


def test_concurrent_fresh_session_db_init_seeds_single_schema_version(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    barrier = threading.Barrier(6)
    errors: list[BaseException] = []
    dbs: list[SessionDB] = []
    lock = threading.Lock()

    def _open() -> None:
        try:
            barrier.wait(timeout=10.0)
            instance = SessionDB(db_path=db_path)
            with lock:
                dbs.append(instance)
        except BaseException as exc:  # pragma: no cover - asserted below
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=_open) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30.0)

    try:
        assert not errors, f"Concurrent SessionDB init failed: {errors!r}"
        assert len(dbs) == 6
        conn = sqlite3.connect(db_path)
        try:
            versions = conn.execute("SELECT version FROM schema_version").fetchall()
            assert versions == [(SCHEMA_VERSION,)]
        finally:
            conn.close()
    finally:
        for instance in dbs:
            instance.close()


def test_concurrent_migration_from_older_schema_version(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    seed = SessionDB(db_path=db_path)
    seed.create_session("legacy-1", source="test")
    seed._conn.execute("UPDATE schema_version SET version = 20")
    seed._conn.commit()
    seed.close()

    barrier = threading.Barrier(4)
    errors: list[BaseException] = []
    dbs: list[SessionDB] = []
    lock = threading.Lock()

    def _open() -> None:
        try:
            barrier.wait(timeout=10.0)
            instance = SessionDB(db_path=db_path)
            with lock:
                dbs.append(instance)
        except BaseException as exc:  # pragma: no cover - asserted below
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=_open) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30.0)

    try:
        assert not errors, f"Concurrent migration failed: {errors!r}"
        assert len(dbs) == 4
        conn = sqlite3.connect(db_path)
        try:
            versions = conn.execute("SELECT version FROM schema_version").fetchall()
            assert versions == [(SCHEMA_VERSION,)]
        finally:
            conn.close()
    finally:
        for instance in dbs:
            instance.close()


def test_mid_migration_failure_rolls_back_and_preserves_schema_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "state.db"
    seed = SessionDB(db_path=db_path)
    seed.create_session("s1", source="test")
    seed._conn.execute("UPDATE schema_version SET version = 24")
    seed._conn.execute(
        "DELETE FROM state_meta WHERE key = 'migration_sentinel'"
    )
    seed._conn.commit()
    seed.close()

    def _failing_dedupe(self, cursor: sqlite3.Cursor) -> None:
        cursor.execute(
            "INSERT INTO state_meta (key, value) VALUES ('migration_sentinel', 'partial')"
        )
        raise RuntimeError("simulated mid-migration crash")

    monkeypatch.setattr(SessionDB, "_dedupe_legacy_system_prompts", _failing_dedupe)

    with pytest.raises(RuntimeError, match="simulated mid-migration crash"):
        SessionDB(db_path=db_path)

    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("SELECT version FROM schema_version").fetchall() == [(24,)]
        assert (
            conn.execute(
                "SELECT value FROM state_meta WHERE key = 'migration_sentinel'"
            ).fetchone()
            is None
        )
    finally:
        conn.close()


def test_ensure_fts_schema_inside_transaction_does_not_implicitly_commit(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    db = SessionDB(db_path=db_path)
    try:
        if not db._fts_enabled:
            pytest.skip("FTS5 not enabled in this SQLite build")
        cursor = db._conn.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            "INSERT INTO state_meta (key, value) VALUES ('tx_fts_test', 'pending')"
        )
        assert db._ensure_fts_schema(cursor, "messages_fts", FTS_SQL) is True
        assert db._conn.in_transaction is True
        db._conn.rollback()
        assert (
            db._conn.execute(
                "SELECT value FROM state_meta WHERE key = 'tx_fts_test'"
            ).fetchone()
            is None
        )
    finally:
        db.close()


def test_two_contenders_race_compression_lock_exactly_one_wins(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    db1 = SessionDB(db_path=db_path)
    db2 = SessionDB(db_path=db_path)
    try:
        barrier = threading.Barrier(2)
        results: dict[str, bool] = {}

        def _contend(name: str, db: SessionDB) -> None:
            barrier.wait(timeout=5.0)
            results[name] = db.try_acquire_compression_lock("sess-race", f"owner-{name}", ttl_seconds=30.0)

        t1 = threading.Thread(target=_contend, args=("a", db1))
        t2 = threading.Thread(target=_contend, args=("b", db2))
        t1.start()
        t2.start()
        t1.join(timeout=10.0)
        t2.join(timeout=10.0)

        assert list(results.values()).count(True) == 1
        assert list(results.values()).count(False) == 1
        winner = "owner-a" if results["a"] else "owner-b"
        assert db1.get_compression_lock_holder("sess-race") == winner
    finally:
        db1.close()
        db2.close()


def test_two_contenders_race_session_turn_lease_exactly_one_wins(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    db1 = SessionDB(db_path=db_path)
    db2 = SessionDB(db_path=db_path)
    try:
        db1.create_session("turn-race", source="test")
        barrier = threading.Barrier(2)
        results: dict[str, bool] = {}

        def _contend(name: str, db: SessionDB) -> None:
            barrier.wait(timeout=5.0)
            results[name] = db.try_acquire_session_turn_lease(
                "turn-race", f"owner-{name}", ttl_seconds=30.0
            )

        t1 = threading.Thread(target=_contend, args=("a", db1))
        t2 = threading.Thread(target=_contend, args=("b", db2))
        t1.start()
        t2.start()
        t1.join(timeout=10.0)
        t2.join(timeout=10.0)

        assert list(results.values()).count(True) == 1
        assert list(results.values()).count(False) == 1
    finally:
        db1.close()
        db2.close()


def test_expired_lease_atomic_takeover_and_wrong_owner_rejected(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    db = SessionDB(db_path=db_path)
    try:
        db.create_session("lease-sess", source="test")

        # Compression lock: wrong-owner refresh/release rejected, expired takeover succeeds.
        assert db.try_acquire_compression_lock("lease-sess", "holder-1", ttl_seconds=0.05) is True
        assert db.refresh_compression_lock("lease-sess", "wrong-holder", ttl_seconds=30.0) is False
        db.release_compression_lock("lease-sess", "wrong-holder")
        assert db.get_compression_lock_holder("lease-sess") == "holder-1"

        time.sleep(0.1)
        assert db.try_acquire_compression_lock("lease-sess", "holder-2", ttl_seconds=30.0) is True
        assert db.get_compression_lock_holder("lease-sess") == "holder-2"
        assert db.refresh_compression_lock("lease-sess", "holder-1", ttl_seconds=30.0) is False
        db.release_compression_lock("lease-sess", "holder-1")
        assert db.get_compression_lock_holder("lease-sess") == "holder-2"

        # Session turn lease: wrong-owner refresh/release rejected, expired takeover succeeds.
        assert db.try_acquire_session_turn_lease("lease-sess", "turn-1", ttl_seconds=0.1) is True
        assert db.refresh_session_turn_lease("lease-sess", "wrong-turn", ttl_seconds=30.0) is False
        db.release_session_turn_lease("lease-sess", "wrong-turn")
        assert db.session_turn_lease_expires_at("lease-sess", "turn-1") is not None

        time.sleep(0.15)
        assert db.try_acquire_session_turn_lease("lease-sess", "turn-2", ttl_seconds=30.0) is True
        assert db.session_turn_lease_expires_at("lease-sess", "turn-1") is None
        assert db.session_turn_lease_expires_at("lease-sess", "turn-2") is not None
        assert db.refresh_session_turn_lease("lease-sess", "turn-1", ttl_seconds=30.0) is False
        db.release_session_turn_lease("lease-sess", "turn-1")
        assert db.session_turn_lease_expires_at("lease-sess", "turn-2") is not None
    finally:
        db.close()
