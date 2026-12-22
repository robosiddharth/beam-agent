"""Concurrent dashboard config writers must not drop each other's mutations.

Only ``PUT /api/config`` (and the ``config_write_scope`` routers) held ``_CONFIG_MUTATION_LOCK``.
The custom-endpoint handlers, the profile-create model write, ``POST /api/model/set`` and
``PUT /api/model/moa`` ran their load→mutate→save cycles on worker threads without it, so a
writer racing the desktop's debounced whole-record autosave interleaved as::

    T1 load (providers={})     T2 load (providers={})
    T1 mutate providers.box    T2 mutate display.x
    T1 save (providers.box)    T2 save (providers={} + display.x)   <- T1's write erased

Both tests force exactly that interleaving and assert both writes land.
"""

from __future__ import annotations

import threading

import pytest
import beam_yaml as yaml


@pytest.fixture
def client(monkeypatch, _isolate_beam_home):
    from starlette.testclient import TestClient

    from beam_cli.config import load_config, save_config
    from beam_cli.web_server import _SESSION_HEADER_NAME, _SESSION_TOKEN, app

    monkeypatch.setattr("beam_cli.model_cost_guard.expensive_model_warning", lambda *_a, **_k: None)
    cfg = load_config()
    cfg["model"] = {"provider": "openrouter", "default": "openai/gpt-5.5"}
    save_config(cfg)

    client = TestClient(app)
    client.headers[_SESSION_HEADER_NAME] = _SESSION_TOKEN
    return client


def _race_second_writer_into_first_writers_save(monkeypatch, first, second, timeout: float = 1.5):
    """Deterministic lost-write interleaving: ``first`` runs until it reaches ``save_config``,
    then ``second`` is started and ``first`` waits (up to ``timeout``) for ``second`` to
    ``load_config`` before saving. Unlocked, ``second`` loads the stale document and its save
    erases ``first``'s mutation. With the RMW lock ``second`` blocks before its load, ``first``'s
    wait times out, and the two writes serialize. Returns ``(first_response, second_response)``."""
    import beam_cli.config as cfg_mod

    real_save, real_load = cfg_mod.save_config, cfg_mod.load_config
    first_at_save, second_loaded = threading.Event(), threading.Event()
    gate = threading.Lock()

    def gated_save(config, *args, **kwargs):
        # The first save_config call in the test is the first writer's (the second has not
        # started yet). Hold it until the second writer has loaded — or the lock kept it out.
        if not first_at_save.is_set():
            first_at_save.set()
            second_loaded.wait(timeout)
            with gate:
                return real_save(config, *args, **kwargs)
        return real_save(config, *args, **kwargs)

    def spied_load(*args, **kwargs):
        cfg = real_load(*args, **kwargs)
        # Any load while the first writer sits blocked in save_config is the second writer's.
        if first_at_save.is_set() and not gate.locked():
            second_loaded.set()
        return cfg

    monkeypatch.setattr(cfg_mod, "save_config", gated_save)
    monkeypatch.setattr(cfg_mod, "load_config", spied_load)

    results: list = [None, None]
    threads = [threading.Thread(target=lambda: results.__setitem__(0, first())),
               threading.Thread(target=lambda: results.__setitem__(1, second()))]
    threads[0].start()
    assert first_at_save.wait(30), "first writer never reached save_config"
    threads[1].start()
    for t in threads:
        t.join(timeout=60)
    return results


def _on_disk() -> dict:
    from beam_constants import get_beam_home
    return yaml.safe_load((get_beam_home() / "config.yaml").read_text(encoding="utf-8"))


def test_custom_endpoint_upsert_racing_config_autosave_keeps_both_writes(client, monkeypatch):
    """Saving a custom endpoint (sync-def handler on a worker thread) while the settings-page
    autosave (PUT /api/config) is in flight: the new ``providers`` entry AND the autosaved field
    both survive."""
    autosave = lambda: client.put(
        "/api/config", json={"config": {"display": {"personality": "canary"}}})
    upsert = lambda: client.post(
        "/api/providers/custom-endpoints",
        json={"id": "racebox", "name": "racebox", "base_url": "http://racebox:8000/v1", "model": "race-model",
              "discover_models": False})

    r1, r2 = _race_second_writer_into_first_writers_save(monkeypatch, autosave, upsert)
    assert r1.status_code == 200, r1.text
    assert r2.status_code == 200, r2.text

    on_disk = _on_disk()
    assert "racebox" in on_disk["providers"]
    assert on_disk["display"]["personality"] == "canary"


def test_custom_endpoint_activate_racing_moa_save_keeps_both_writes(client, monkeypatch):
    """Two worker-thread writers (custom-endpoint activate vs MoA save) serialize through the
    same lock — the ``model`` switch and the ``moa`` section are both on disk afterwards."""
    from beam_cli.config import load_config, save_config

    cfg = load_config()
    cfg["providers"] = {"racebox": {"base_url": "http://racebox:8000/v1", "model": "race-model", "api_key": "k"}}
    save_config(cfg)

    activate = lambda: client.post("/api/providers/custom-endpoints/racebox/activate")
    moa = lambda: client.put(
        "/api/model/moa",
        json={"reference_models": [{"provider": "openrouter", "model": "openai/gpt-5.5"}],
              "aggregator": {"provider": "openrouter", "model": "openai/gpt-5.5"}})

    r1, r2 = _race_second_writer_into_first_writers_save(monkeypatch, activate, moa)
    assert r1.status_code == 200, r1.text
    assert r2.status_code == 200, r2.text

    on_disk = _on_disk()
    assert on_disk["model"]["provider"] == "racebox"
    assert on_disk["moa"]["aggregator"]["model"] == "openai/gpt-5.5"


def test_messaging_platform_update_racing_config_autosave_keeps_both_writes(client, monkeypatch):
    """PUT /api/messaging/platforms/{id} writes .env and platforms.<id>.enabled under
    config_write_scope so a concurrent PUT /api/config cannot drop either mutation."""
    monkeypatch.setattr(
        "beam_cli.web_routers.messaging._notify_multiplexer_hot_serve",
        lambda _profile: False,
    )
    autosave = lambda: client.put(
        "/api/config", json={"config": {"display": {"personality": "messaging-canary"}}})
    platform_update = lambda: client.put(
        "/api/messaging/platforms/telegram",
        json={"enabled": True, "env": {"TELEGRAM_ALLOWED_USERS": "123456"}})

    r1, r2 = _race_second_writer_into_first_writers_save(monkeypatch, autosave, platform_update)
    assert r1.status_code == 200, r1.text
    assert r2.status_code == 200, r2.text

    on_disk = _on_disk()
    assert on_disk["display"]["personality"] == "messaging-canary"
    assert on_disk["platforms"]["telegram"]["enabled"] is True


def test_config_raw_update_serializes_under_config_write_scope(client, monkeypatch):
    """PUT /api/config/raw must hold config_write_scope (both _CONFIG_MUTATION_LOCK
    and beam_cli.config._CONFIG_LOCK) across read_raw_config -> save_config."""
    import beam_cli.config as cfg_mod
    import beam_cli.web_routers.analytics as analytics_mod

    observed = {}
    real_save = cfg_mod.save_config

    def spying_save(config, *args, **kwargs):
        # Verify the current thread holds _CONFIG_LOCK before save_config enters it
        # (RLock acquire(blocking=False) succeeds, and we can also check lock contention
        # from a second thread).
        contended = []

        def _probe():
            got = cfg_mod._CONFIG_LOCK.acquire(blocking=False)
            contended.append(not got)
            if got:
                cfg_mod._CONFIG_LOCK.release()

        t = threading.Thread(target=_probe)
        t.start()
        t.join(timeout=5)
        observed["config_lock_held"] = contended == [True]
        return real_save(config, *args, **kwargs)

    monkeypatch.setattr(analytics_mod, "save_config", spying_save)
    raw = yaml.safe_dump({"model": {"provider": "openrouter", "default": "openai/gpt-5.5"}})
    resp = client.put("/api/config/raw", json={"yaml_text": raw})
    assert resp.status_code == 200, resp.text
    assert observed.get("config_lock_held") is True


def test_config_write_scope_serializes_with_config_lock_caller(monkeypatch, _isolate_beam_home):
    """A writer holding beam_cli.config._CONFIG_LOCK (as tui_gateway/methods_tools.py and
    methods_voice.py do) must serialize against config_write_scope so neither drops updates."""
    import beam_cli.config as cfg_mod
    from beam_cli.web_routers._common import config_write_scope

    def _web_writer():
        with config_write_scope(None):
            cfg = cfg_mod.load_config()
            cfg.setdefault("display", {})["personality"] = "from-web"
            cfg_mod.save_config(cfg)

    def _rpc_writer():
        with cfg_mod._CONFIG_LOCK:
            cfg = cfg_mod.load_config()
            cfg.setdefault("wake_word", {})["enabled"] = True
            cfg_mod.save_config(cfg)

    _race_second_writer_into_first_writers_save(monkeypatch, _web_writer, _rpc_writer)

    on_disk = _on_disk()
    assert on_disk["display"]["personality"] == "from-web"
    assert on_disk["wake_word"]["enabled"] is True


def test_persist_wake_enabled_holds_config_lock(monkeypatch, _isolate_beam_home):
    """tui_gateway.methods_voice._persist_wake_enabled must hold beam_cli.config._CONFIG_LOCK
    around save_config_value so it cannot race atomic_roundtrip_yaml_update."""
    import beam_cli.config as cfg_mod
    import cli
    from tui_gateway import methods_voice

    observed = {}
    real_save_value = cli.save_config_value

    def spying_save_value(key, value):
        contended = []

        def _probe():
            got = cfg_mod._CONFIG_LOCK.acquire(blocking=False)
            contended.append(not got)
            if got:
                cfg_mod._CONFIG_LOCK.release()

        t = threading.Thread(target=_probe)
        t.start()
        t.join(timeout=5)
        observed["config_lock_held"] = contended == [True]
        return real_save_value(key, value)

    monkeypatch.setattr(cli, "save_config_value", spying_save_value)
    assert methods_voice._persist_wake_enabled(True) is True
    assert observed.get("config_lock_held") is True
    assert _on_disk()["wake_word"]["enabled"] is True


def test_write_config_key_serializes_with_config_write_scope(monkeypatch, _isolate_beam_home):
    """tui_gateway.server._write_config_key must hold beam_cli.config._CONFIG_LOCK so it
    serializes against config_write_scope with zero lost keys."""
    import beam_cli.config as cfg_mod
    from beam_cli.web_routers._common import config_write_scope
    from tui_gateway import server as tui_server

    cfg_mod.save_config({"model": {"provider": "openrouter", "default": "openai/gpt-5.5"}})

    real_save = cfg_mod.save_config
    real_load_raw = tui_server._load_cfg_raw
    first_at_save, second_loaded = threading.Event(), threading.Event()
    gate = threading.Lock()

    def gated_save(config, *args, **kwargs):
        if not first_at_save.is_set():
            first_at_save.set()
            second_loaded.wait(1.5)
            with gate:
                return real_save(config, *args, **kwargs)
        return real_save(config, *args, **kwargs)

    def spied_load_raw():
        data = real_load_raw()
        if first_at_save.is_set() and not gate.locked():
            second_loaded.set()
        return data

    monkeypatch.setattr(cfg_mod, "save_config", gated_save)
    monkeypatch.setattr(tui_server, "_load_cfg_raw", spied_load_raw)

    def _web_writer():
        with config_write_scope(None):
            cfg = cfg_mod.load_config()
            cfg.setdefault("display", {})["personality"] = "from-web"
            cfg_mod.save_config(cfg)

    def _tui_writer():
        tui_server._write_config_key("approvals.mode", "smart")

    t1 = threading.Thread(target=_web_writer)
    t2 = threading.Thread(target=_tui_writer)
    t1.start()
    assert first_at_save.wait(30), "web writer never reached save_config"
    t2.start()
    t1.join(timeout=60)
    t2.join(timeout=60)

    on_disk = _on_disk()
    assert on_disk["display"]["personality"] == "from-web"
    assert on_disk["approvals"]["mode"] == "smart"
