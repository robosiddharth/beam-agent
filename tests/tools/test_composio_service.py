"""Tests for profile-scoped ComposioService and toolset gating."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

from beam_services.composio_service import ComposioService
from tools.composio_tool import check_composio_requirements


def test_composio_inert_without_key(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAM_HOME", str(tmp_path))
    monkeypatch.delenv("COMPOSIO_API_KEY", raising=False)
    svc = ComposioService()
    assert svc.is_authenticated() is False
    assert check_composio_requirements() is False
    status = svc.get_status()
    assert status["authenticated"] is False
    assert status["status"] == "unauthenticated"


def test_composio_persists_per_profile_user_id(tmp_path, monkeypatch):
    profile_a = tmp_path / "profile_a"
    profile_b = tmp_path / "profile_b"
    monkeypatch.delenv("COMPOSIO_API_KEY", raising=False)

    monkeypatch.setenv("BEAM_HOME", str(profile_a))
    svc = ComposioService()
    uid_a1 = svc.get_user_id()
    uid_a2 = svc.get_user_id()
    assert uid_a1 == uid_a2
    assert uid_a1 != "default"
    assert (profile_a / "composio.json").exists()

    monkeypatch.setenv("BEAM_HOME", str(profile_b))
    uid_b = svc.get_user_id()
    assert uid_b != uid_a1
    assert uid_b != "default"


def test_composio_set_key_toolkits_connect_execute_mocked(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAM_HOME", str(tmp_path))
    monkeypatch.delenv("COMPOSIO_API_KEY", raising=False)
    svc = ComposioService()
    svc.set_api_key("uak_test_key_12345")
    assert svc.is_authenticated() is True

    persisted = json.loads((tmp_path / "composio.json").read_text(encoding="utf-8"))
    assert persisted["api_key"] == "uak_test_key_12345"

    expected_uid = svc.get_user_id()

    with patch("beam_services.composio_service.requests.get") as mock_get:
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"items": [{"slug": "slack", "name": "Slack", "description": "Chat"}]}
        mock_get.return_value = resp
        toolkits = svc.list_toolkits(force_refresh=True)
        assert any(t["slug"] == "slack" for t in toolkits)

    with patch("beam_services.composio_service.requests.post") as mock_post:
        sess_resp = MagicMock(status_code=201)
        sess_resp.json.return_value = {"session_id": "sess_1"}
        link_resp = MagicMock(status_code=201)
        link_resp.json.return_value = {"redirect_url": "https://connect.composio.dev/link/abc", "connected_account_id": "conn_1"}
        mock_post.side_effect = [sess_resp, link_resp]

        conn = svc.initiate_connection("slack")
        assert conn["success"] is True
        assert conn["redirect_url"] == "https://connect.composio.dev/link/abc"
        assert mock_post.call_args_list[0].kwargs["json"]["user_id"] == expected_uid

    with patch("beam_services.composio_service.requests.post") as mock_post:
        exec_resp = MagicMock(status_code=200)
        exec_resp.json.return_value = {"data": {"ok": True}, "log_id": "log_1"}
        mock_post.return_value = exec_resp

        res = svc.execute_tool("SLACK_SEND_MESSAGE", {"channel": "#general", "text": "hi"})
        assert res["success"] is True
        assert mock_post.call_args.kwargs["json"]["user_id"] == expected_uid
