"""Comprehensive automated test suite for BTIE (Beam Television Interface Engine)."""

import asyncio
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from tools.tv import (
    ContentResolver,
    ResolvedContent,
    TVAutomationEngine,
    TVBrand,
    TVDevice,
    TVDeviceVault,
    TVPowerState,
    get_adapter,
    get_tv_tools_for_agent,
    resolve_mac_from_arp,
    tv_discover,
    tv_input,
    tv_pair,
    tv_play,
    tv_power,
    tv_search,
    tv_status,
    tv_volume,
)
from tools.tv.catalog.models import (
    SMART_TV_CATALOG,
    get_all_catalog_entries,
    lookup_tv_by_model_or_brand,
)
from tools.tv.discovery.scanner import TVScanner
from tools.tv.onboarding import ask_user_tv_brand_cli


class TestTVTypes:
    def test_brand_parsing(self):
        assert TVBrand.from_string("lg") == TVBrand.LG_WEBOS
        assert TVBrand.from_string("webos") == TVBrand.LG_WEBOS
        assert TVBrand.from_string("samsung") == TVBrand.SAMSUNG_TIZEN
        assert TVBrand.from_string("tizen") == TVBrand.SAMSUNG_TIZEN
        assert TVBrand.from_string("android") == TVBrand.ANDROID_TV
        assert TVBrand.from_string("google tv") == TVBrand.ANDROID_TV
        assert TVBrand.from_string("sony") == TVBrand.ANDROID_TV
        assert TVBrand.from_string("shield") == TVBrand.ANDROID_TV
        assert TVBrand.from_string("roku") == TVBrand.ROKU
        assert TVBrand.from_string("vizio") == TVBrand.VIZIO

        with pytest.raises(ValueError):
            TVBrand.from_string("microwave_brand")

    def test_device_serialization(self):
        dev = TVDevice(
            id="living_room_tv",
            brand=TVBrand.LG_WEBOS,
            name="Living Room LG OLED",
            ip="192.168.1.100",
            mac="AA:BB:CC:DD:EE:FF",
            port=3000,
            room="living_room",
            auth_data={"client_key": "test_key_123"},
        )
        d = dev.to_dict()
        assert d["id"] == "living_room_tv"
        assert d["brand"] == "lg_webos"
        assert d["auth_data"]["client_key"] == "test_key_123"

        restored = TVDevice.from_dict(d)
        assert restored.id == dev.id
        assert restored.brand == TVBrand.LG_WEBOS
        assert restored.mac == dev.mac


class TestTVDeviceVault:
    def test_vault_crud_and_persistence(self, tmp_path):
        vault_file = tmp_path / "test_tv_vault.json"
        vault = TVDeviceVault(vault_file)

        assert vault.list_devices() == []
        assert vault.get_active_device() is None

        dev1 = TVDevice(
            id="lg_1",
            brand=TVBrand.LG_WEBOS,
            name="Living Room TV",
            ip="192.168.1.50",
            mac="11:22:33:44:55:66",
            room="living_room",
        )
        vault.register_device(dev1)

        dev2 = TVDevice(
            id="samsung_1",
            brand=TVBrand.SAMSUNG_TIZEN,
            name="Bedroom TV",
            ip="192.168.1.60",
            mac="AA:BB:CC:11:22:33",
            room="bedroom",
        )
        vault.register_device(dev2, set_active=False)

        assert len(vault.list_devices()) == 2
        assert vault.get_active_device().id == "lg_1"

        # Test reload from file
        new_vault = TVDeviceVault(vault_file)
        assert len(new_vault.list_devices()) == 2
        assert new_vault.get_device("lg_1") is not None
        assert new_vault.get_device("samsung_1") is not None

        # Fuzzy search
        assert new_vault.find_device("bedroom").id == "samsung_1"
        assert new_vault.find_device("Living Room TV").id == "lg_1"
        assert new_vault.find_device("samsung").id == "samsung_1"
        assert new_vault.find_device("").id == "lg_1"

        # Switch active
        assert new_vault.set_active_device("samsung_1") is True
        assert new_vault.get_active_device().id == "samsung_1"

        # Remove
        assert new_vault.remove_device("lg_1") is True
        assert len(new_vault.list_devices()) == 1


class TestContentResolver:
    def test_resolve_known_titles(self):
        resolver = ContentResolver()

        # Stranger things on Netflix
        res = resolver.resolve("Stranger Things", brand=TVBrand.LG_WEBOS)
        assert res.platform == "netflix"
        assert res.app_id == "netflix"
        assert "80057281" in res.content_uri

        # Stranger things on Android TV
        res_atv = resolver.resolve("Stranger Things", brand=TVBrand.ANDROID_TV)
        assert res_atv.app_id == "com.netflix.ninja"
        assert "https://www.netflix.com/title/80057281" in res_atv.content_uri

        # Dune on Max
        res_dune = resolver.resolve("Dune 2", brand=TVBrand.SAMSUNG_TIZEN)
        assert res_dune.platform == "max"
        assert res_dune.app_id == "3202303030310"

    def test_resolve_youtube_video_id(self):
        resolver = ContentResolver()
        res = resolver.resolve("https://www.youtube.com/watch?v=dQw4w9WgXcQ", brand=TVBrand.LG_WEBOS)
        assert res.platform == "youtube"
        assert "dQw4w9WgXcQ" in res.content_uri

    def test_resolve_search_queries(self):
        resolver = ContentResolver()
        res = resolver.resolve("lofi beats", platform_hint="youtube", brand=TVBrand.ANDROID_TV)
        assert res.platform == "youtube"
        assert "search_query=lofi+beats" in res.content_uri

        res_nflx = resolver.resolve("Inception", platform_hint="netflix", brand=TVBrand.LG_WEBOS, is_search=True)
        assert res_nflx.platform == "netflix"
        assert "nflx://www.netflix.com/search?q=Inception" in res_nflx.content_uri


class TestBrandAdapters:
    @pytest.mark.asyncio
    async def test_lg_adapter_operations(self):
        dev = TVDevice(
            id="lg_test",
            brand=TVBrand.LG_WEBOS,
            name="LG Test TV",
            ip="192.168.1.42",
            mac="AA:BB:CC:11:22:33",
        )
        adapter = get_adapter(dev)
        assert await adapter.connect() is True

        # Test power
        assert await adapter.power_on() is True
        assert await adapter.get_power_state() == TVPowerState.ON

        # Test volume
        assert await adapter.set_volume(30) is True
        vol = await adapter.get_volume()
        assert vol["level"] == 30

        # Test mute
        assert await adapter.set_mute(True) is True
        assert (await adapter.get_volume())["muted"] is True

        # Test launch app
        assert await adapter.launch_app("netflix", "m=https://www.netflix.com/title/80057281") is True
        assert await adapter.get_current_app() == "netflix"

        # Test power off
        assert await adapter.power_off() is True
        assert await adapter.get_power_state() == TVPowerState.OFF

    @pytest.mark.asyncio
    async def test_samsung_adapter_operations(self):
        dev = TVDevice(
            id="sam_test",
            brand=TVBrand.SAMSUNG_TIZEN,
            name="Samsung Test TV",
            ip="192.168.1.43",
            mac="11:22:33:AA:BB:CC",
        )
        adapter = get_adapter(dev)
        assert await adapter.connect() is True
        assert await adapter.launch_app("111299001912") is True
        assert await adapter.set_input("HDMI2") is True
        assert await adapter.set_volume(25) is True

    @pytest.mark.asyncio
    async def test_android_tv_adapter_operations(self):
        dev = TVDevice(
            id="atv_test",
            brand=TVBrand.ANDROID_TV,
            name="Sony Android TV",
            ip="192.168.1.44",
            mac="22:33:44:55:66:77",
        )
        adapter = get_adapter(dev)
        assert await adapter.connect() is True
        assert await adapter.launch_app("com.netflix.ninja") is True
        assert await adapter.get_current_app() == "com.netflix.ninja"

    @pytest.mark.asyncio
    async def test_roku_adapter_operations(self):
        dev = TVDevice(
            id="roku_test",
            brand=TVBrand.ROKU,
            name="Roku TV",
            ip="192.168.1.45",
        )
        adapter = get_adapter(dev)
        assert await adapter.connect() is True
        assert await adapter.launch_app("12") is True


class TestTVAutomationEngineAndTools:
    @pytest.mark.asyncio
    async def test_engine_intent_actions(self, tmp_path):
        vault_file = tmp_path / "test_engine_vault.json"
        vault = TVDeviceVault(vault_file)
        engine = TVAutomationEngine(vault=vault)

        # Register mock TV
        dev = TVDevice(
            id="living_room_tv",
            brand=TVBrand.LG_WEBOS,
            name="Living Room TV",
            ip="192.168.1.50",
            mac="AA:BB:CC:DD:EE:FF",
            room="living_room",
        )
        vault.register_device(dev, set_active=True)

        # 1. Power ON
        res_power = await engine.power("on")
        assert res_power.success is True
        assert res_power.action == "power"
        assert res_power.details["power"] == "on"

        # 2. Play show via deep link
        res_play = await engine.play("Stranger Things")
        assert res_play.success is True
        assert res_play.action == "play"
        assert res_play.details["platform"] == "netflix"
        assert "80057281" in res_play.details["content_uri"]
        assert res_play.verified is True

        # 3. Search in-app
        res_search = await engine.search("lofi beats", app_hint="youtube")
        assert res_search.success is True
        assert res_search.action == "search"
        assert "lofi+beats" in res_search.details["uri"]

        # 4. Volume level
        res_vol = await engine.volume(level=28)
        assert res_vol.success is True
        assert res_vol.details["level"] == 28

        # 5. Switch Input
        res_input = await engine.set_input("HDMI 2")
        assert res_input.success is True
        assert "HDMI 2" in res_input.message

        # 6. Check Status
        res_stat = await engine.status()
        assert res_stat.success is True
        assert res_stat.details["brand"] == "lg_webos"

    def test_agent_tool_filtering_and_no_dpad_keys(self, tmp_path):
        vault_file = tmp_path / "test_filter_vault.json"
        vault = TVDeviceVault(vault_file)
        engine = TVAutomationEngine(vault=vault)

        dev = TVDevice(
            id="lg_tv",
            brand=TVBrand.LG_WEBOS,
            name="LG TV",
            ip="192.168.1.50",
            mac="AA:BB:CC:11:22:33",
        )
        vault.register_device(dev)

        tools = get_tv_tools_for_agent(engine)
        tool_names = [t["name"] for t in tools]

        # Verify exact 6 high-level intent tools
        assert "tv_power" in tool_names
        assert "tv_play" in tool_names
        assert "tv_search" in tool_names
        assert "tv_volume" in tool_names
        assert "tv_input" in tool_names
        assert "tv_status" in tool_names

        # Strict check: NO D-pad navigational arrow keys cluttering the prompt
        for name in tool_names:
            assert "up" not in name
            assert "down" not in name
            assert "left" not in name
            assert "right" not in name
            assert "dpad" not in name
            assert "key" not in name

    def test_onboarding_cli_selection(self):
        # Test simulated user selecting option '1' (LG)
        brand = ask_user_tv_brand_cli(input_func=lambda _: "1")
        assert brand == TVBrand.LG_WEBOS

        # Option '2' (Samsung)
        brand_sam = ask_user_tv_brand_cli(input_func=lambda _: "2")
        assert brand_sam == TVBrand.SAMSUNG_TIZEN

        # Option '3' (Android TV)
        brand_atv = ask_user_tv_brand_cli(input_func=lambda _: "3")
        assert brand_atv == TVBrand.ANDROID_TV

        # Direct text query for non-technical users: "Sony Bravia"
        brand_bravia = ask_user_tv_brand_cli(input_func=lambda _: "Sony Bravia")
        assert brand_bravia == TVBrand.ANDROID_TV

        # Direct text query: "The Frame"
        brand_frame = ask_user_tv_brand_cli(input_func=lambda _: "The Frame")
        assert brand_frame == TVBrand.SAMSUNG_TIZEN


class TestSmartTVCatalog:
    def test_catalog_breadth_and_entries(self):
        entries = get_all_catalog_entries()
        assert len(entries) >= 15
        brand_names = [e.brand_name.lower() for e in entries]
        assert "samsung" in brand_names
        assert "lg" in brand_names
        assert "sony" in brand_names
        assert "tcl" in brand_names
        assert "hisense" in brand_names
        assert "roku" in brand_names
        assert "vizio" in brand_names
        assert "xiaomi" in brand_names

    def test_fuzzy_tv_model_resolution(self):
        # Sony Bravia XR -> Android TV
        res_sony = lookup_tv_by_model_or_brand("Sony Bravia XR A95L")
        assert res_sony is not None
        assert res_sony.brand_name == "Sony"
        assert res_sony.os_protocol == TVBrand.ANDROID_TV
        assert res_sony.pairing_type == "pin"

        # LG OLED C3 -> webOS
        res_lg = lookup_tv_by_model_or_brand("LG OLED C3")
        assert res_lg is not None
        assert res_lg.brand_name == "LG"
        assert res_lg.os_protocol == TVBrand.LG_WEBOS
        assert res_lg.pairing_type == "screen_prompt"

        # Samsung The Frame -> Tizen
        res_sam = lookup_tv_by_model_or_brand("The Frame LS03B")
        assert res_sam is not None
        assert res_sam.brand_name == "Samsung"
        assert res_sam.os_protocol == TVBrand.SAMSUNG_TIZEN
        assert res_sam.pairing_type == "screen_prompt"

        # TCL QM8 -> Google TV
        res_tcl_g = lookup_tv_by_model_or_brand("TCL QM8 Mini-LED")
        assert res_tcl_g is not None
        assert res_tcl_g.os_protocol == TVBrand.ANDROID_TV

        # TCL Roku -> Roku OS
        res_tcl_r = lookup_tv_by_model_or_brand("TCL Roku TV")
        assert res_tcl_r is not None
        assert res_tcl_r.os_protocol == TVBrand.ROKU
        assert res_tcl_r.pairing_type == "instant"

        # Hisense U8K -> Google TV
        res_hisense = lookup_tv_by_model_or_brand("Hisense U8K Series")
        assert res_hisense is not None
        assert res_hisense.os_protocol == TVBrand.ANDROID_TV

        # Xiaomi Mi TV -> Android TV
        res_xiaomi = lookup_tv_by_model_or_brand("Mi TV 4X")
        assert res_xiaomi is not None
        assert res_xiaomi.os_protocol == TVBrand.ANDROID_TV

        # Shield TV -> Nvidia
        res_shield = lookup_tv_by_model_or_brand("Shield TV Pro")
        assert res_shield is not None
        assert res_shield.brand_name == "NVIDIA"
        assert res_shield.os_protocol == TVBrand.ANDROID_TV

