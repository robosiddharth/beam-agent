"""Recovery must surface partial results and preserve live files on copy failures."""

import json
import shutil
from pathlib import Path

import pytest

from beam_cli import backup


@pytest.fixture
def saved(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAM_HOME", str(tmp_path))
    snapshot = backup._quick_snapshot_root(tmp_path) / "saved"
    snapshot.mkdir(parents=True)
    (snapshot / "config.yaml").write_text("model: saved\n", encoding="utf-8")
    (snapshot / "notes.txt").write_text("notes", encoding="utf-8")
    (snapshot / "manifest.json").write_text(json.dumps({
        "id": "saved", "files": {"notes.txt": 5, "config.yaml": 13}
    }), encoding="utf-8")
    (tmp_path / "config.yaml").write_text("model: current\n", encoding="utf-8")
    return snapshot


def test_missing_member_reports_incomplete_restore(tmp_path, saved):
    (saved / "config.yaml").unlink()
    assert backup.restore_quick_snapshot("saved", beam_home=tmp_path) is False
    assert (tmp_path / "notes.txt").read_text() == "notes"
    assert (tmp_path / "config.yaml").read_text() == "model: current\n"


def test_copy_interruption_keeps_live_settings(tmp_path, saved, monkeypatch):
    copy = shutil.copy2

    def interrupt(src, dst):
        if src == saved / "config.yaml":
            Path(dst).write_bytes(b"model:")
            raise OSError("disk full")
        return copy(src, dst)

    monkeypatch.setattr(shutil, "copy2", interrupt)
    result = backup.restore_quick_snapshot("saved", beam_home=tmp_path)
    assert (tmp_path / "config.yaml").read_text() == "model: current\n"
    assert result is False
    assert not list(tmp_path.glob("*.partial"))


def test_restore_after_interrupted_migration_recovers_settings_and_chat(tmp_path, monkeypatch):
    from beam_state import SessionDB

    monkeypatch.setenv("BEAM_HOME", str(tmp_path))
    config = tmp_path / "config.yaml"
    config.write_text("model: original\n", encoding="utf-8")
    db = SessionDB(db_path=tmp_path / "state.db")
    try:
        db.create_session("chat", "desktop", model="original")
        db.append_message(session_id="chat", role="user", content="saved question")
        db.append_message(session_id="chat", role="assistant", content="saved reply")
        original = db.get_messages_as_conversation("chat")
        snapshot = backup.create_quick_snapshot(beam_home=tmp_path)
        assert snapshot
        config.write_text("model: [", encoding="utf-8")
        db.append_message(session_id="chat", role="user", content="after snapshot")
        assert len(db.get_messages_as_conversation("chat")) == 3
    finally:
        db.close()

    assert backup.restore_quick_snapshot(snapshot, beam_home=tmp_path)
    assert config.read_text() == "model: original\n"
    reopened = SessionDB(db_path=tmp_path / "state.db")
    try:
        assert reopened.get_messages_as_conversation("chat") == original
    finally:
        reopened.close()


def test_broken_manifest_leaves_settings_alone(tmp_path, saved):
    (saved / "manifest.json").write_bytes(b'{"files":')
    assert backup.restore_quick_snapshot("saved", beam_home=tmp_path) is False
    assert (tmp_path / "config.yaml").read_text() == "model: current\n"


def test_failed_automatic_recovery_preserves_remaining_jobs(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAM_HOME", str(tmp_path))
    jobs = tmp_path / "cron" / "jobs.json"
    jobs.parent.mkdir()
    jobs.write_text('{"jobs":[{"id":"a"},{"id":"b"}]}', encoding="utf-8")
    snapshot = backup.create_quick_snapshot(beam_home=tmp_path)
    assert snapshot
    remaining = '{"jobs":[{"id":"a"}]}'
    jobs.write_text(remaining, encoding="utf-8")

    def interrupted_copy(src, dst):
        Path(dst).write_bytes(b'{"jobs":')
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copy2", interrupted_copy)
    assert backup.restore_cron_jobs_if_emptied(snapshot, beam_home=tmp_path) is None
    assert jobs.read_text() == remaining
