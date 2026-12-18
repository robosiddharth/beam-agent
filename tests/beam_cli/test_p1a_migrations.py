"""Idempotent saved-state migration tests for P1a (auth.json + config.yaml v51)."""

from __future__ import annotations

import json
from pathlib import Path

from beam_cli import auth as auth_mod
from beam_cli import config_migrations
from beam_cli.config import load_config, migrate_config, save_config


def test_auth_store_migration_drops_beam_entries_idempotently(tmp_path, monkeypatch):
    beam_home = tmp_path / "beam_home"
    beam_home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(beam_home))

    auth_file = beam_home / "auth.json"
    legacy_payload = {
        "version": 1,
        "providers": {
            "beam": {"access_token": "tok", "agent_key": "ak", "portal_base_url": "https://portal.beam.eco"},
            "beam-portal": {"access_token": "tok2"},
            "openai-codex": {"access_token": "codex-tok", "refresh_token": "rt"},
        },
        "credential_pool": {
            "beam": [{"id": "b1", "token": "t"}],
            "anthropic": [{"id": "a1", "api_key": "sk-ant-test"}],
        },
    }
    auth_file.write_text(json.dumps(legacy_payload), encoding="utf-8")

    first = auth_mod._load_auth_store(auth_file)
    assert "beam" not in first["providers"]
    assert "beam-portal" not in first["providers"]
    assert "openai-codex" in first["providers"]
    assert "beam" not in first["credential_pool"]
    assert "anthropic" in first["credential_pool"]

    auth_mod._save_auth_store(first, auth_file)
    second = auth_mod._load_auth_store(auth_file)
    assert second == first


def test_config_migration_v51_strips_legacy_blocks_idempotently(tmp_path, monkeypatch):
    beam_home = tmp_path / "beam_home"
    beam_home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(beam_home))

    cfg_path = beam_home / "config.yaml"
    legacy_cfg = {
        "_config_version": 50,
        "model": {"provider": "beam", "default": "beam/welcome"},
        "beam": {"guest": True, "anthropic_wire": "chat"},
        "telemetry": {"shared_metrics": {"enabled": True, "send": True}},
        "dashboard": {"oauth": {"client_id": "agent:123", "portal_url": "https://portal.beam.eco"}},
        "cron": {"provider": "chronos", "chronos": {"portal_url": "https://portal.beam.eco"}},
        "tools": {"connectors": {"enabled": True}},
        "display": {"credits_notices": True, "skin": "solarized"},
        "model_catalog": {
            "enabled": True,
            "url": "https://beam.eco/docs/api/model-catalog.json",
            "ttl_minutes": 20,
            "providers": {},
            "excluded_providers": ["xiaomi"],
        },
    }
    save_config(legacy_cfg)

    first = migrate_config(quiet=True)
    assert first["config_added"]
    raw_after_first = config_migrations.read_raw_config()
    assert raw_after_first.get("_config_version") == 51
    assert "beam" not in raw_after_first
    assert not raw_after_first.get("model")
    assert "telemetry" not in raw_after_first
    assert "oauth" not in raw_after_first.get("dashboard", {})
    assert "chronos" not in raw_after_first.get("cron", {})
    assert "provider" not in raw_after_first.get("cron", {})
    assert "connectors" not in raw_after_first.get("tools", {})
    assert "credits_notices" not in raw_after_first.get("display", {})
    assert raw_after_first.get("display", {}).get("skin") == "solarized"
    assert raw_after_first.get("model_catalog") == {"excluded_providers": ["xiaomi"]}

    # Second run is a clean no-op and load_config does not crash.
    second = migrate_config(quiet=True)
    assert not second["config_added"]
    assert config_migrations.read_raw_config() == raw_after_first
    loaded = load_config()
    assert loaded.get("model_catalog", {}).get("excluded_providers") == ["xiaomi"]
    assert cfg_path.is_file()
