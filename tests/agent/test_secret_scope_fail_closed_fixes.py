"""Regression tests for fail-closed secret scope handling under multiplexing."""

from __future__ import annotations

import os
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from agent import secret_scope as ss
from agent.auxiliary_client import _scoped_key_env
from agent.i18n import get_language
from beam_cli.web_routers import composio as composio_router
from beam_services.composio_service import ComposioService
from gateway.platforms._shared import get_scoped_secret
from gateway.session import _slack_tools_loaded
from tools.openrouter_client import check_api_key
from tools.terminal_tool_sudo import _transform_sudo_command


@pytest.fixture(autouse=True)
def _restore_multiplex_state():
    was_active = ss.is_multiplex_active()
    try:
        yield
    finally:
        ss.set_multiplex_active(was_active)


def _enter_unscoped_multiplex(monkeypatch):
    monkeypatch.setenv("COMPOSIO_API_KEY", "sk-ambient-composio")
    monkeypatch.setenv("GATEWAY_PROXY_URL", "https://ambient-proxy.example")
    monkeypatch.setenv("GATEWAY_PROXY_KEY", "pk-ambient")
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-ambient")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-ambient-openai")
    monkeypatch.setenv("BEAM_LANGUAGE", "es")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-ambient")
    monkeypatch.setenv("SUDO_PASSWORD", "ambient-sudo")
    ss.set_multiplex_active(True)


def test_multiplex_unscoped_sites_fail_closed(monkeypatch):
    _enter_unscoped_multiplex(monkeypatch)

    with pytest.raises(ss.UnscopedSecretError):
        ComposioService()._load_stored_key()

    with pytest.raises(ss.UnscopedSecretError):
        get_scoped_secret("OPENAI_API_KEY")

    with pytest.raises(ss.UnscopedSecretError):
        _scoped_key_env("OPENAI_API_KEY")

    with pytest.raises(ss.UnscopedSecretError):
        get_language()

    with pytest.raises(ss.UnscopedSecretError):
        check_api_key()

    with pytest.raises(ss.UnscopedSecretError):
        _transform_sudo_command("sudo ls")

    # _slack_tools_loaded returns False on error (never borrows SLACK_BOT_TOKEN).
    assert _slack_tools_loaded() is False


def test_gateway_run_turn_proxy_helpers_fail_closed(monkeypatch):
    from gateway.run_turn import GatewayTurnMixin

    _enter_unscoped_multiplex(monkeypatch)
    runner = object.__new__(GatewayTurnMixin)

    with pytest.raises(ss.UnscopedSecretError):
        runner._get_proxy_url()


@pytest.mark.asyncio
async def test_gateway_run_turn_proxy_key_fails_closed(monkeypatch):
    from gateway.run_turn import GatewayTurnMixin

    _enter_unscoped_multiplex(monkeypatch)
    runner = object.__new__(GatewayTurnMixin)
    runner._get_proxy_url = lambda: "https://proxy.example"

    with pytest.raises(ss.UnscopedSecretError):
        await runner._run_agent_via_proxy(
            message="hi",
            context_prompt="",
            history=[],
            source=MagicMock(),
            session_id="s1",
            session_key="k1",
            run_generation=1,
        )


def test_composio_service_isolates_cached_keys_per_profile(tmp_path, monkeypatch):
    profile_a = tmp_path / "profile_a"
    profile_b = tmp_path / "profile_b"
    profile_a.mkdir()
    profile_b.mkdir()
    monkeypatch.delenv("COMPOSIO_API_KEY", raising=False)

    svc = ComposioService()

    monkeypatch.setenv("BEAM_HOME", str(profile_a))
    svc.set_api_key("uak_profile_a_key")
    assert svc.get_api_key() == "uak_profile_a_key"

    monkeypatch.setenv("BEAM_HOME", str(profile_b))
    assert svc.get_api_key() is None
    svc.set_api_key("uak_profile_b_key")
    assert svc.get_api_key() == "uak_profile_b_key"

    monkeypatch.setenv("BEAM_HOME", str(profile_a))
    assert svc.get_api_key() == "uak_profile_a_key"


def test_composio_unwritable_config_returns_http_500(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAM_HOME", str(tmp_path))
    monkeypatch.delenv("COMPOSIO_API_KEY", raising=False)
    svc = ComposioService()
    monkeypatch.setattr(composio_router, "_get_service", lambda: svc)

    def _boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", _boom)

    payload = composio_router.SetKeyPayload(api_key="uak_test_key")
    with pytest.raises(HTTPException) as exc_info:
        composio_router.set_composio_key(payload)
    assert exc_info.value.status_code == 500
    assert svc._api_key is None


def test_composio_mutating_route_requires_profile_under_multiplex(monkeypatch):
    ss.set_multiplex_active(True)
    payload = composio_router.SetKeyPayload(api_key="uak_test_key")
    with pytest.raises(HTTPException) as exc_info:
        composio_router.set_composio_key(payload)
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_audio_elevenlabs_voices_reads_key_inside_profile_scope(tmp_path, monkeypatch):
    from beam_cli.web_routers import audio
    from tui_gateway import launch_profile_policy

    was_snapshot = launch_profile_policy._snapshot
    try:
        profile_a = tmp_path / "home"
        profile_b = profile_a / "profiles" / "b"
        profile_a.mkdir()
        profile_b.mkdir(parents=True)
        (profile_a / ".env").write_text("ELEVENLABS_API_KEY=sk-default\n", encoding="utf-8")
        (profile_b / ".env").write_text("", encoding="utf-8")

        monkeypatch.setenv("BEAM_HOME", str(profile_a))
        monkeypatch.setenv("ELEVENLABS_API_KEY", "sk-default")
        monkeypatch.setattr(
            audio.urllib.request,
            "urlopen",
            MagicMock(side_effect=AssertionError("must not call ElevenLabs with default profile key")),
        )

        result = await audio.get_elevenlabs_voices(profile="b")
        assert result == {"available": False, "voices": []}
    finally:
        launch_profile_policy._snapshot = was_snapshot
