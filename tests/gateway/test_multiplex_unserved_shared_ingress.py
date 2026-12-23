"""Multiplex secondaries that enable shared-ingress Relay must not be
silently unserved: one INFO per skipped platform, a stamped ``<profile>:<platform>`` status
entry, and the loud "not being served" WARNING when no profile (default included) runs it."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path

import pytest

from gateway import run as gateway_run
from gateway.config import GatewayConfig, Platform, PlatformConfig
from gateway.run import GatewayRunner


def _runner():
    runner = GatewayRunner.__new__(GatewayRunner)
    runner.config = GatewayConfig(multiplex_profiles=True)
    runner._running = True
    runner.adapters = {}
    runner._failed_platforms = {}
    runner._profile_adapters = {}
    runner._profile_failed_platforms = {}
    runner._background_tasks = set()
    runner._snapshot_profile_busy_modes = lambda *a, **k: None
    runner._platform_lock_takeover_on_start = True
    runner._startup_fail_fatal_config = lambda reason: None
    return runner


def _install_secondary(monkeypatch, runner, stamps):
    @contextmanager
    def fake_scope(profile_home, *, hydrate_secrets=True):
        yield

    monkeypatch.setattr(gateway_run, "_profile_runtime_scope", fake_scope)
    monkeypatch.setattr(gateway_run, "_load_gateway_config", dict)
    monkeypatch.setattr("beam_cli.env_loader.hydrate_profile_secret_sources", lambda home: {})
    monkeypatch.setattr("beam_cli.plugins.discover_plugins", lambda: None)
    monkeypatch.setattr(
        "gateway.config.load_gateway_config",
        lambda: GatewayConfig(
            multiplex_profiles=True,
            platforms={Platform.RELAY: PlatformConfig(enabled=True)},
        ),
    )
    monkeypatch.setattr(
        runner, "_update_platform_runtime_status",
        lambda key, **kw: stamps.append((key, kw)),
    )
    runner._create_adapter = lambda platform, config: pytest.fail("shared ingress must never build a secondary adapter")


@pytest.mark.asyncio
async def test_boot_replays_the_launch_ledger_before_secondaries_and_watchers(monkeypatch, tmp_path):
    """The gateway's idle notification loop (``_async_delegation_watcher``, spawned after this phase)
    reads ``completion_queue`` directly, so the launch profile's durable completions must already
    be queued by the boot hook — in the LAUNCH scope, before any secondary is bound (#123265)."""
    from tools import async_delegation, process_registry as pr_mod
    monkeypatch.setenv("BEAM_HOME", str(tmp_path / "launch"))
    monkeypatch.setattr(pr_mod.process_registry, "_completions_restored", False)
    order = []
    monkeypatch.setattr(async_delegation, "restore_undelivered_completions",
                        lambda q: order.append(("restore", async_delegation._db_path())) or 0)
    runner = _runner()

    async def secondaries():
        order.append(("secondaries", None))
        return 0

    runner._start_secondary_profile_adapters = secondaries
    runner._unserved_shared_ingress_warnings = list
    assert await runner._start_secondary_profiles(0, []) == (False, 0)
    assert order == [("restore", tmp_path / "launch" / "state.db"), ("secondaries", None)]
