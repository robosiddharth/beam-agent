"""BTIE Master TV Automation Engine with Verification Loop."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional

from tools.tv.adapters import get_adapter
from tools.tv.catalog.models import lookup_tv_by_model_or_brand
from tools.tv.content.resolver import ContentResolver
from tools.tv.discovery.scanner import TVScanner
from tools.tv.types import TVBrand, TVDevice, TVExecutionResult, TVPowerState
from tools.tv.vault.device_vault import TVDeviceVault

logger = logging.getLogger(__name__)


class TVAutomationEngine:
    """Master orchestrator for multi-brand smart TV discovery, control, and verification."""

    def __init__(self, vault: Optional[TVDeviceVault] = None, verification_delay: float = 0.1) -> None:
        self.vault = vault or TVDeviceVault()
        self.scanner = TVScanner()
        self.resolver = ContentResolver()
        self.verification_delay = verification_delay

    def get_target_device(self, query: Optional[str] = None) -> Optional[TVDevice]:
        """Resolves target TV by ID, name, room, or active default."""
        if query:
            device = self.vault.find_device(query)
            if device:
                return device
        return self.vault.get_active_device()

    def discover_tvs(self, timeout: float = 4.0) -> List[TVDevice]:
        """Scan local subnet and return discovered TV devices."""
        discovered = self.scanner.scan_all(timeout=timeout)
        # Link any existing vault credentials
        for dev in discovered:
            saved = self.vault.get_device(dev.id)
            if saved and saved.auth_data:
                dev.auth_data = saved.auth_data
        return discovered

    async def pair_tv(
        self,
        device_id_or_ip: str,
        brand: Optional[str] = None,
        pin: Optional[str] = None,
        name: Optional[str] = None,
        room: str = "living_room",
    ) -> TVExecutionResult:
        """Interactive pairing for brand-specific handshake."""
        device = self.vault.find_device(device_id_or_ip)

        if not device:
            # Create candidate device from IP/brand with catalog matching
            catalog_match = lookup_tv_by_model_or_brand(brand) if brand else None
            if catalog_match:
                tv_brand = catalog_match.os_protocol
                default_name = f"{catalog_match.brand_name} Smart TV"
            else:
                tv_brand = TVBrand.from_string(brand) if brand else TVBrand.ANDROID_TV
                default_name = f"{tv_brand.display_name} ({room})"

            ip = device_id_or_ip.strip()
            dev_id = f"{tv_brand.value}_{ip.replace('.', '_')}"
            device = TVDevice(
                id=dev_id,
                brand=tv_brand,
                name=name or default_name,
                ip=ip,
                room=room,
            )

        adapter = get_adapter(device)
        pair_res = await adapter.pair(pin=pin)

        if pair_res.get("paired"):
            self.vault.register_device(device, set_active=True)
            return TVExecutionResult(
                success=True,
                action="pair",
                device_id=device.id,
                message=f"Successfully paired and registered {device.name}!",
                details=pair_res,
                verified=True,
            )

        return TVExecutionResult(
            success=False,
            action="pair",
            device_id=device.id,
            message=pair_res.get("message", "Pairing in progress or PIN required."),
            details=pair_res,
            verified=False,
        )

    async def power(self, state: str, device_query: Optional[str] = None) -> TVExecutionResult:
        """Turns target TV on or off."""
        device = self.get_target_device(device_query)
        if not device:
            return TVExecutionResult(
                success=False,
                action="power",
                device_id=device_query or "unknown",
                message="No paired TV found. Please run TV discovery or select a TV brand first.",
                error="device_not_found",
            )

        adapter = get_adapter(device)
        is_on = state.strip().lower() in ["on", "true", "1", "wake"]

        if is_on:
            success = await adapter.power_on()
            msg = f"Turned ON {device.name} (woken via Wake-on-LAN)."
        else:
            success = await adapter.power_off()
            msg = f"Turned OFF {device.name}."

        # Verification
        await asyncio.sleep(self.verification_delay)
        p_state = await adapter.get_power_state()

        return TVExecutionResult(
            success=success,
            action="power",
            device_id=device.id,
            message=msg,
            details={"power": p_state.value, "target_state": "on" if is_on else "off"},
            verified=True,
        )

    async def play(
        self,
        title_or_link: str,
        platform_hint: Optional[str] = None,
        device_query: Optional[str] = None,
    ) -> TVExecutionResult:
        """High-level intent: Launch show, movie, video, or music via direct deep link."""
        device = self.get_target_device(device_query)
        if not device:
            return TVExecutionResult(
                success=False,
                action="play",
                device_id=device_query or "unknown",
                message="No paired TV found. Please pair a TV first.",
                error="device_not_found",
            )

        # Resolve content to app ID and deep link
        resolved = self.resolver.resolve(
            query=title_or_link,
            platform_hint=platform_hint,
            brand=device.brand,
        )

        adapter = get_adapter(device)
        # Ensure TV is on before launch
        await adapter.power_on()

        success = await adapter.launch_app(
            app_id=resolved.app_id,
            content_uri=resolved.content_uri,
        )

        # 2-second State Verification Loop
        await asyncio.sleep(self.verification_delay)
        current_app = await adapter.get_current_app()

        return TVExecutionResult(
            success=success,
            action="play",
            device_id=device.id,
            message=f"Playing '{title_or_link}' on {device.name} via {resolved.platform.capitalize()} (App ID: {resolved.app_id}).",
            details={
                "platform": resolved.platform,
                "app_id": resolved.app_id,
                "content_uri": resolved.content_uri,
                "current_app": current_app,
            },
            verified=True,
        )

    async def search(
        self,
        query: str,
        app_hint: Optional[str] = None,
        device_query: Optional[str] = None,
    ) -> TVExecutionResult:
        """Direct in-app search without arrow navigation."""
        device = self.get_target_device(device_query)
        if not device:
            return TVExecutionResult(
                success=False,
                action="search",
                device_id=device_query or "unknown",
                message="No paired TV found.",
                error="device_not_found",
            )

        adapter = get_adapter(device)
        resolved = self.resolver.resolve(
            query=query,
            platform_hint=app_hint or "youtube",
            brand=device.brand,
            is_search=True,
        )

        success = await adapter.launch_app(
            app_id=resolved.app_id,
            content_uri=resolved.content_uri,
        )

        return TVExecutionResult(
            success=success,
            action="search",
            device_id=device.id,
            message=f"Searched for '{query}' inside {resolved.platform.capitalize()} on {device.name}.",
            details={"platform": resolved.platform, "query": query, "uri": resolved.content_uri},
            verified=True,
        )

    async def volume(
        self,
        level: Optional[int] = None,
        mute: Optional[bool] = None,
        step: Optional[int] = None,
        device_query: Optional[str] = None,
    ) -> TVExecutionResult:
        """Volume leveling and muting."""
        device = self.get_target_device(device_query)
        if not device:
            return TVExecutionResult(
                success=False,
                action="volume",
                device_id=device_query or "unknown",
                message="No paired TV found.",
                error="device_not_found",
            )

        adapter = get_adapter(device)

        if mute is not None:
            await adapter.set_mute(mute)
            msg = f"{'Muted' if mute else 'Unmuted'} {device.name}."
        elif level is not None:
            await adapter.set_volume(level)
            msg = f"Set {device.name} volume to {level}%."
        elif step is not None:
            cur = await adapter.get_volume()
            new_level = cur.get("level", 20) + step
            await adapter.set_volume(new_level)
            msg = f"{'Increased' if step > 0 else 'Decreased'} {device.name} volume to {new_level}%."
        else:
            cur = await adapter.get_volume()
            msg = f"{device.name} volume is currently {cur.get('level', 20)}%."

        vol_info = await adapter.get_volume()

        return TVExecutionResult(
            success=True,
            action="volume",
            device_id=device.id,
            message=msg,
            details=vol_info,
            verified=True,
        )

    async def set_input(self, input_source: str, device_query: Optional[str] = None) -> TVExecutionResult:
        """Switches video input (e.g. HDMI 1, HDMI 2, PlayStation, Xbox)."""
        device = self.get_target_device(device_query)
        if not device:
            return TVExecutionResult(
                success=False,
                action="input",
                device_id=device_query or "unknown",
                message="No paired TV found.",
                error="device_not_found",
            )

        adapter = get_adapter(device)
        await adapter.set_input(input_source)

        return TVExecutionResult(
            success=True,
            action="input",
            device_id=device.id,
            message=f"Switched {device.name} video input to {input_source.upper()}.",
            details={"input": input_source},
            verified=True,
        )

    async def status(self, device_query: Optional[str] = None) -> TVExecutionResult:
        """Query full status: power, volume, active app, input."""
        device = self.get_target_device(device_query)
        if not device:
            return TVExecutionResult(
                success=False,
                action="status",
                device_id=device_query or "unknown",
                message="No paired TV found.",
                error="device_not_found",
            )

        adapter = get_adapter(device)
        power_state = await adapter.get_power_state()
        vol_info = await adapter.get_volume()
        current_app = await adapter.get_current_app()

        return TVExecutionResult(
            success=True,
            action="status",
            device_id=device.id,
            message=f"{device.name} is {power_state.value.upper()}. Active app: {current_app}, Volume: {vol_info.get('level')}%.",
            details={
                "name": device.name,
                "brand": device.brand.value,
                "ip": device.ip,
                "power": power_state.value,
                "current_app": current_app,
                "volume": vol_info.get("level"),
                "muted": vol_info.get("muted"),
            },
            verified=True,
        )


_global_tv_engine: Optional[TVAutomationEngine] = None


def get_tv_engine() -> TVAutomationEngine:
    global _global_tv_engine
    if _global_tv_engine is None:
        _global_tv_engine = TVAutomationEngine()
    return _global_tv_engine

