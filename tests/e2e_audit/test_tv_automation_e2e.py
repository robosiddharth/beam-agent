"""E2E audit tests for Multi-Brand TV Automation across registry, API, vault, and catalog."""

from __future__ import annotations

from pathlib import Path

import pytest


def test_tv_tools_registered_in_registry_and_toolsets():
    """TV tools must be discoverable by the AI agent via tools.registry and toolsets."""
    import toolsets
    from tools.registry import registry

    assert "tv" in toolsets.TOOLSETS, "Missing 'tv' toolset in toolsets.TOOLSETS"
    registered = set(registry.get_all_tool_names()) if hasattr(registry, "get_all_tool_names") else set(getattr(registry, "_tools", {}).keys())
    expected = {"tv_power", "tv_play", "tv_search", "tv_volume", "tv_input", "tv_status", "tv_discover", "tv_pair"}
    missing = expected - registered
    assert not missing, f"TV tools missing from registry: {sorted(missing)}"


def test_tv_http_routes_mounted_on_web_server():
    """TV HTTP routes must be mounted on FastAPI app and 'tv' listed in configurable toolsets."""
    from beam_cli import tools_config
    from beam_cli.web_server import app

    known_toolsets = {ts_key for ts_key, _, _ in tools_config._get_effective_configurable_toolsets()}
    assert "tv" in known_toolsets, "Missing 'tv' in configurable toolsets"

    route_paths = {getattr(r, "path", "") for r in app.routes}
    assert any(p.startswith("/api/tools/tv") or p.startswith("/api/tv") for p in route_paths), (
        "No TV HTTP routes mounted on beam_cli.web_server.app"
    )


def test_tv_vault_find_device_miss_returns_none_and_respects_beam_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """TVDeviceVault.find_device must return None on miss and resolve path via get_beam_home()."""
    from tools.tv.types import TVBrand, TVDevice
    from tools.tv.vault.device_vault import TVDeviceVault

    monkeypatch.setenv("BEAM_HOME", str(tmp_path))
    vault = TVDeviceVault()
    assert tmp_path in vault.path.parents, (
        f"TVDeviceVault ignored BEAM_HOME ({tmp_path}); used {vault.path}"
    )

    living_room = TVDevice(
        id="lg_webos_192_168_1_50",
        brand=TVBrand.LG_WEBOS,
        name="Living Room LG",
        ip="192.168.1.50",
        room="living_room",
    )
    vault.register_device(living_room, set_active=True)

    # Querying an unknown TV or unregistered IP must NOT return Living Room LG
    assert vault.find_device("Kitchen") is None, "find_device('Kitchen') falsely fell back to active device"
    assert vault.find_device("192.168.1.99") is None, "find_device('192.168.1.99') falsely fell back to active device"
    assert vault.find_device("192.168.1.50") is not None, "find_device should match exact IP"


def test_tv_catalog_lookup_avoids_substring_false_positives():
    """Catalog fuzzy lookup must not match 'the' or 'box' inside unrelated words."""
    from tools.tv.catalog.models import lookup_tv_by_model_or_brand

    assert lookup_tv_by_model_or_brand("Theater TV") is None
    assert lookup_tv_by_model_or_brand("Xbox Series X") is None
    assert lookup_tv_by_model_or_brand("Sony Bravia XR") is not None
