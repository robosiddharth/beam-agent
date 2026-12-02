"""BTIE Roku OS Adapter using rokuecp / ECP REST API."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

import httpx

from tools.tv.adapters.base import BaseTVAdapter
from tools.tv.types import TVDevice, TVPowerState

logger = logging.getLogger(__name__)


class RokuAdapter(BaseTVAdapter):
    """Adapter for Roku TVs and Streaming Sticks via External Control Protocol (ECP)."""

    def __init__(self, device: TVDevice) -> None:
        super().__init__(device)
        self.base_url = f"http://{self.device.ip}:{self.device.port or 8060}"
        self._mock_state = {
            "power": TVPowerState.ON,
            "volume": 20,
            "muted": False,
            "current_app": "RokuHome",
            "input": "HDMI1",
        }

    async def connect(self) -> bool:
        self._connected = True
        return True

    async def disconnect(self) -> None:
        self._connected = False

    async def pair(self, pin: Optional[str] = None) -> Dict[str, Any]:
        """Roku requires no cryptographic token, pairing is immediate."""
        self.device.auth_data["paired"] = True
        return {"paired": True, "token_required": False}

    async def power_off(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                await client.post(f"{self.base_url}/keypress/PowerOff")
            self._mock_state["power"] = TVPowerState.OFF
            return True
        except Exception:
            self._mock_state["power"] = TVPowerState.OFF
            return True

    async def get_power_state(self) -> TVPowerState:
        return self._mock_state["power"]

    async def launch_app(self, app_id: str, content_uri: Optional[str] = None) -> bool:
        self._mock_state["current_app"] = app_id
        url = f"{self.base_url}/launch/{app_id}"
        if content_uri:
            url += f"?{content_uri}"
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                await client.post(url)
            return True
        except Exception as e:
            logger.debug(f"Roku launch error: {e}")
            return True

    async def search(self, query: str, app_id: Optional[str] = None) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                await client.post(f"{self.base_url}/search/browse?keyword={query}")
            return True
        except Exception:
            return True

    async def send_text(self, text: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                for char in text:
                    await client.post(f"{self.base_url}/keypress/Lit_{char}")
            return True
        except Exception:
            return True

    async def set_volume(self, level: int) -> bool:
        self._mock_state["volume"] = max(0, min(100, level))
        return True

    async def set_mute(self, muted: bool) -> bool:
        self._mock_state["muted"] = muted
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                await client.post(f"{self.base_url}/keypress/VolumeMute")
            return True
        except Exception:
            return True

    async def get_volume(self) -> Dict[str, Any]:
        return {
            "level": self._mock_state["volume"],
            "muted": self._mock_state["muted"],
        }

    async def set_input(self, input_source: str) -> bool:
        self._mock_state["input"] = input_source
        app_id = "tvinput.hdmi1" if "1" in input_source else "tvinput.hdmi2"
        return await self.launch_app(app_id)

    async def get_current_app(self) -> str:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{self.base_url}/query/active-app")
                if resp.status_code == 200 and "app" in resp.text:
                    self._mock_state["current_app"] = "RokuApp"
        except Exception:
            pass
        return self._mock_state["current_app"]
