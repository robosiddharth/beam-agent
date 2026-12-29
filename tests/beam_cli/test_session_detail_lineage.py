"""The Desktop can open a continuation before the next sidebar refresh."""

import pytest

from beam_cli import web_server_sessions
from beam_cli.web_routers.sessions import get_session_detail
from beam_state import SessionDB


@pytest.mark.asyncio
async def test_direct_lookup_distinguishes_compression_from_a_branch(tmp_path, monkeypatch):
    path = tmp_path / "state.db"
    db = SessionDB(db_path=path)
    try:
        db.create_session("root", source="tui")
        db.end_session("root", "compression")
        db.create_session("tip", source="tui", parent_session_id="root")
        db.create_session("fork", source="tui", parent_session_id="root",
                          model_config={"_branched_from": "root"})
    finally:
        db.close()

    monkeypatch.setattr(web_server_sessions, "_open_session_db_for_profile",
                        lambda profile, *, read_only: SessionDB(db_path=path, read_only=read_only))
    tip = await get_session_detail("tip")
    assert tip["_lineage_root_id"] == "root"
    assert tip["_lineage_ids"] == ["root", "tip"]
    assert tip["continuation_kind"] == "compression"
    fork = await get_session_detail("fork")
    assert not fork.get("_lineage_root_id")
    assert fork["parent_session_id"] == "root"
