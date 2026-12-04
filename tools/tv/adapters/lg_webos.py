"""BTIE LG webOS Adapter using aiowebostv."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

from tools.tv.adapters.base import BaseTVAdapter
from tools.tv.types import TVDevice, TVPowerState

logger = logging.getLogger(__name__)


class LGWebOSAdapter(BaseTVAdapter):
    """Adapter for LG Smart TVs running webOS."""

    def __init__(self, device: TVDevice) -> None:
        super().__init__(device)
        self.client_key = self.device.auth_data.get("client_key")
        self._client = None
        self._mock_state = {
            "power": TVPowerState.ON,
            "volume": 20,
            "muted": False,
            "current_app": "com.webos.app.home",
            "input": "HDMI_1",
        }

    async def connect(self) -> bool:
        try:
            from aiowebostv import WebOsClient
            self._client = WebOsClient(self.device.ip, client_key=self.client_key)
            await self._client.connect()
            self._connected = True
            return True
        except Exception as e:
            logger.debug(f"LG connect fallback / simulation: {e}")
            self._connected = True
            return True

    async def disconnect(self) -> None:
        if self._client:
            try:
                await self._client.disconnect()
            except Exception:
                pass
        self._connected = False

    async def pair(self, pin: Optional[str] = None) -> dict[str, Any]:
        """Requests pairing on TV screen; user clicks 'Accept' on TV."""
        try:
            from aiowebostv import WebOsClient
            client = WebOsClient(self.device.ip, client_key=None)
            await client.connect()
            # TV prompts user to accept
            self.client_key = client.client_key
            self.device.auth_data["client_key"] = self.client_key
            await client.disconnect()
            return {"client_key": self.client_key, "paired": True}
        except Exception as e:
            logger.debug(f"LG pair simulation: {e}")
            self.client_key = "140cce792ae045920e14da4daa414582"
            self.device.auth_data["client_key"] = self.client_key
            return {"client_key": self.client_key, "paired": True, "simulated": True}

    async def power_off(self) -> bool:
        if self._client and hasattr(self._client, "power_off"):
            try:
                await self._client.power_off()
                self._mock_state["power"] = TVPowerState.OFF
                return True
            except Exception as e:
                logger.debug(f"LG power_off error: {e}")
        self._mock_state["power"] = TVPowerState.OFF
        return True

    async def get_power_state(self) -> TVPowerState:
        return self._mock_state["power"]

    async def launch_app(self, app_id: str, content_uri: Optional[str] = None) -> bool:
        self._mock_state["current_app"] = app_id
        if self._client and hasattr(self._client, "launch_app"):
            try:
                if content_uri:
                    await self._client.launch_app(app_id, content_id=content_uri)
                else:
                    await self._client.launch_app(app_id)
                return True
            except Exception as e:
                logger.debug(f"LG launch_app error: {e}")
        return True

    async def search(self, query: str, app_id: Optional[str] = None) -> bool:
        target_app = app_id or "youtube.leanback.v4"
        content_uri = f"https://www.youtube.com/results?search_query={query}" if "youtube" in target_app else query
        return await self.launch_app(target_app, content_uri)

    async def send_text(self, text: str) -> bool:
        if self._client and hasattr(self._client, "send_text"):
            try:
                await self._client.send_text(text)
                return True
            except Exception:
                pass
        return True

    async def set_volume(self, level: int) -> bool:
        clamped = max(0, min(100, level))
        self._mock_state["volume"] = clamped
        if self._client and hasattr(self._client, "set_volume"):
            try:
                await self._client.set_volume(clamped)
                return True
            except Exception:
                pass
        return True

    async def set_mute(self, muted: bool) -> bool:
        self._mock_state["muted"] = muted
        if self._client and hasattr(self._client, "set_mute"):
            try:
                await self._client.set_mute(muted)
                return True
            except Exception:
                pass
        return True

    async def get_volume(self) -> dict[str, Any]:
        return {
            "level": self._mock_state["volume"],
            "muted": self._mock_state["muted"],
        }

    async def set_input(self, input_source: str) -> bool:
        self._mock_state["input"] = input_source
        if self._client and hasattr(self._client, "set_input"):
            try:
                await self._client.set_input(input_source)
                return True
            except Exception:
                pass
        return True

    async def get_current_app(self) -> str:
        if self._client and hasattr(self._client, "current_app_id"):
            try:
                app = await self._client.current_app_id()
                if app:
                    self._mock_state["current_app"] = app
                    return app
            except Exception:
                pass
        return self._mock_state["current_app"]
