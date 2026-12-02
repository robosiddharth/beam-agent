"""Dashboard chat workspace picker: ``GET /api/chat/workspaces`` + ``resolve_chat_cwd``.

A fresh dashboard chat can be aimed at a host directory (the same projects/repos the
Desktop sidebar lists); a dead path fails closed instead of silently landing in the
dashboard's launch dir.
"""

from pathlib import Path

import pytest
from fastapi import HTTPException

from beam_cli import web_server
from beam_cli.web_routers import chat_workspaces

pytest.importorskip("starlette.testclient")
from starlette.testclient import TestClient


@pytest.fixture
def client():
    previous = getattr(web_server.app.state, "auth_required", None)
    web_server.app.state.auth_required = False
    test_client = TestClient(web_server.app)
    test_client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    try:
        yield test_client
    finally:
        if previous is None:
            try:
                delattr(web_server.app.state, "auth_required")
            except AttributeError:
                pass
        else:
            web_server.app.state.auth_required = previous


def test_workspaces_lists_projects_and_discovered_repos(client, tmp_path):
    """Explicit project folders AND the discovery cache both surface; the payload names the
    default cwd a chat lands in when nothing is picked."""
    from beam_cli import projects_db as pdb

    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    repo_dir = tmp_path / "scanned"
    repo_dir.mkdir()
    with pdb.connect_closing() as conn:
        pdb.create_project(conn, name="Demo", folders=[str(proj_dir)])
        pdb.record_discovered_repos(conn, [(str(repo_dir), "scanned")], replace=True, policy_key="k")

    body = client.get("/api/chat/workspaces").json()

    assert [p["name"] for p in body["projects"]] == ["Demo"]
    assert body["projects"][0]["folders"][0]["path"] == str(proj_dir)
    assert str(repo_dir) in {r["root"] for r in body["repos"]}
    assert Path(body["default_cwd"]).is_dir()
    assert body["home"] == str(Path.home())


def test_resolve_chat_cwd_fails_closed(tmp_path):
    """A picked directory must exist and be absolute; a missing one is a 400 (never the
    launch-dir fallback); unset means no override."""
    assert chat_workspaces.resolve_chat_cwd("") is None
    with pytest.raises(HTTPException) as exc:
        chat_workspaces.resolve_chat_cwd(str(tmp_path / "gone"))
    assert exc.value.status_code == 400

    assert chat_workspaces.resolve_chat_cwd(str(tmp_path)) == str(tmp_path)
