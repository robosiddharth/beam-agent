import asyncio
import time
import beam_cli.config as _cfg_mod
import beam_cli.web_models as _web_models
import beam_cli.web_routers.messaging as _rt_messaging
import beam_cli.web_server_messaging as _web_server_messaging


class _FakeProc:
    def __init__(self, lines=None, returncode=0):
        self.stdout = iter(lines or [])
        self._returncode = returncode
        self.terminated = False
        self.killed = False
        self.pid = 12345

    def poll(self):
        return None if not self.terminated and not self.killed else self._returncode

    def wait(self, timeout=None):
        return self._returncode

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True








def test_apply_whatsapp_onboarding_saves_pairing_policy(monkeypatch):
    from beam_cli import web_server as ws

    saved = {}
    removed = []
    enabled = []

    monkeypatch.setattr(_cfg_mod, "save_env_value", lambda key, value: saved.setdefault(key, value))
    monkeypatch.setattr(_cfg_mod, "remove_env_value", lambda key: removed.append(key))
    monkeypatch.setattr(_web_server_messaging, "_write_platform_enabled", lambda platform, value: enabled.append((platform, value)))
    monkeypatch.setattr(
        _web_server_messaging,
        "_restart_gateway_after_whatsapp_onboarding",
        lambda profile=None: {"restart_started": True, "restart_pid": 12345},
    )

    record = _web_server_messaging._WhatsAppOnboardingSession(
        proc=None,
        mode="bot",
        allowed_users="",
        session_path="/tmp/session",
        expires_at="2099-01-01T00:00:00Z",
        expires_at_ts=time.time() + 600,
        status="connected",
    )
    _web_server_messaging._whatsapp_onboarding_sessions.clear()
    _web_server_messaging._whatsapp_onboarding_sessions["pairing"] = record

    result = asyncio.run(
        _rt_messaging.apply_whatsapp_onboarding(
            "pairing",
            _web_models.WhatsAppOnboardingApply(mode="bot", allowed_users=""),
        )
    )

    assert result["ok"] is True
    assert saved["WHATSAPP_MODE"] == "bot"
    assert saved["WHATSAPP_DM_POLICY"] == "pairing"
    assert saved["WHATSAPP_ENABLED"] == "true"
    assert "WHATSAPP_ALLOWED_USERS" not in removed
    assert enabled == [("whatsapp", True)]
    assert "pairing" not in _web_server_messaging._whatsapp_onboarding_sessions


def test_start_whatsapp_onboarding_existing_creds_returns_linked_account(monkeypatch, tmp_path):
    from beam_cli import web_server as ws

    session_dir = tmp_path / "session"
    session_dir.mkdir()
    (session_dir / "creds.json").write_text(
        '{"me":{"id":"15551234567:1@s.whatsapp.net","name":"Beam Bot"}}',
        encoding="utf-8",
    )

    old_proc = _FakeProc(returncode=1)
    old_record = _web_server_messaging._WhatsAppOnboardingSession(
        proc=old_proc,
        mode="bot",
        allowed_users="",
        session_path=str(session_dir),
        expires_at="2099-01-01T00:00:00Z",
        expires_at_ts=time.time() + 600,
    )
    _web_server_messaging._whatsapp_onboarding_sessions.clear()
    _web_server_messaging._whatsapp_onboarding_sessions["old"] = old_record
    monkeypatch.setattr(_web_server_messaging, "_whatsapp_session_path", lambda: session_dir)
    monkeypatch.setattr(ws.secrets, "token_urlsafe", lambda size: "existing-creds")

    result = asyncio.run(
        _rt_messaging.start_whatsapp_onboarding(
            _web_models.WhatsAppOnboardingStart(mode="self-chat", allowed_users="")
        )
    )

    assert result["pairing_id"] == "existing-creds"
    assert result["status"] == "connected"
    assert result["qr_payload"] is None
    assert result["account_id"] == "15551234567:1@s.whatsapp.net"
    assert result["account_name"] == "Beam Bot"
    assert result["account_phone"] == "15551234567"
    assert old_record.status == "cancelled"
    assert old_proc.terminated is True
    assert _web_server_messaging._whatsapp_onboarding_sessions["existing-creds"].account_phone == "15551234567"
    _web_server_messaging._whatsapp_onboarding_sessions.clear()


def test_apply_whatsapp_onboarding_rejects_cross_profile(monkeypatch):
    import pytest
    from fastapi import HTTPException

    saved = {}
    monkeypatch.setattr(_cfg_mod, "save_env_value", lambda key, value: saved.setdefault(key, value))
    monkeypatch.setattr(_web_server_messaging, "_write_platform_enabled", lambda *a, **k: saved.setdefault("enabled", True))
    monkeypatch.setattr(
        _web_server_messaging,
        "_restart_gateway_after_whatsapp_onboarding",
        lambda profile=None: saved.setdefault("restarted", True),
    )

    record = _web_server_messaging._WhatsAppOnboardingSession(
        proc=None,
        mode="bot",
        allowed_users="",
        session_path="/tmp/session-a",
        expires_at="2099-01-01T00:00:00Z",
        expires_at_ts=time.time() + 600,
        status="connected",
        profile="profile-a",
    )
    _web_server_messaging._whatsapp_onboarding_sessions.clear()
    _web_server_messaging._whatsapp_onboarding_sessions["pair-a"] = record
    try:
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(
                _rt_messaging.apply_whatsapp_onboarding(
                    "pair-a",
                    _web_models.WhatsAppOnboardingApply(mode="bot", profile="profile-b"),
                )
            )
        assert exc_info.value.status_code == 403
        assert saved == {}
        assert "pair-a" in _web_server_messaging._whatsapp_onboarding_sessions

        with pytest.raises(HTTPException) as exc_info_q:
            asyncio.run(
                _rt_messaging.apply_whatsapp_onboarding(
                    "pair-a",
                    _web_models.WhatsAppOnboardingApply(mode="bot"),
                    profile="profile-b",
                )
            )
        assert exc_info_q.value.status_code == 403
        assert saved == {}
        assert "pair-a" in _web_server_messaging._whatsapp_onboarding_sessions
    finally:
        _web_server_messaging._whatsapp_onboarding_sessions.clear()


def test_apply_whatsapp_onboarding_allows_equivalent_default_profile(monkeypatch):
    saved = {}
    monkeypatch.setattr(_cfg_mod, "save_env_value", lambda key, value: saved.setdefault(key, value))
    monkeypatch.setattr(_web_server_messaging, "_write_platform_enabled", lambda *a, **k: saved.setdefault("enabled", True))
    monkeypatch.setattr(
        _web_server_messaging,
        "_restart_gateway_after_whatsapp_onboarding",
        lambda profile=None: {"restart_started": True},
    )
    monkeypatch.setattr("beam_cli.profiles.profile_matches_home", lambda name, home=None: name == "default")

    record = _web_server_messaging._WhatsAppOnboardingSession(
        proc=None,
        mode="bot",
        allowed_users="",
        session_path="/tmp/session-default",
        expires_at="2099-01-01T00:00:00Z",
        expires_at_ts=time.time() + 600,
        status="connected",
        profile=None,
    )
    _web_server_messaging._whatsapp_onboarding_sessions.clear()
    _web_server_messaging._whatsapp_onboarding_sessions["pair-default"] = record
    try:
        result = asyncio.run(
            _rt_messaging.apply_whatsapp_onboarding(
                "pair-default",
                _web_models.WhatsAppOnboardingApply(mode="bot", profile="default"),
                profile="current",
            )
        )
        assert result["ok"] is True
        assert saved["WHATSAPP_ENABLED"] == "true"
        assert "pair-default" not in _web_server_messaging._whatsapp_onboarding_sessions
    finally:
        _web_server_messaging._whatsapp_onboarding_sessions.clear()


def test_cancel_whatsapp_onboarding_marks_cancelled_and_terminates():
    proc = _FakeProc(returncode=0)
    record = _web_server_messaging._WhatsAppOnboardingSession(
        proc=proc,
        mode="bot",
        allowed_users="",
        session_path="/tmp/session-cancel",
        expires_at="2099-01-01T00:00:00Z",
        expires_at_ts=time.time() + 600,
        status="waiting",
    )
    _web_server_messaging._whatsapp_onboarding_sessions.clear()
    _web_server_messaging._whatsapp_onboarding_sessions["cancel-me"] = record
    try:
        result = asyncio.run(_rt_messaging.cancel_whatsapp_onboarding("cancel-me"))
        assert result == {"ok": True}
        assert record.status == "cancelled"
        assert proc.terminated is True
        assert "cancel-me" not in _web_server_messaging._whatsapp_onboarding_sessions
    finally:
        _web_server_messaging._whatsapp_onboarding_sessions.clear()




