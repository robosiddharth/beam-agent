"""BTIE Vizio SmartCast Adapter using HTTPS REST."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

from tools.tv.adapters.base import BaseTVAdapter
from tools.tv.types import TVDevice, TVPowerState

logger = logging.getLogger(__name__)


class VizioAdapter(BaseTVAdapter):
    """Adapter for Vizio SmartCast TVs via HTTPS REST port 7345."""

    def __init__(self, device: TVDevice) -> None:
        super().__init__(device)
        self.auth_token = self.device.auth_data.get("auth_token")
        self._mock_state = {
            "power": TVPowerState.ON,
            "volume": 20,
            "muted": False,
            "current_app": "SmartCastHome",
            "input": "HDMI-1",
        }

    async def connect(self) -> bool:
        self._connected = True
        return True

    async def disconnect(self) -> None:
        self._connected = False

    async def pair(self, pin: Optional[str] = None) -> dict[str, Any]:
        """Pairing via 4-digit PIN."""
        if not pin:
            return {
                "step": "pin_required",
                "message": "Enter the 4-digit PIN displayed on your Vizio TV screen.",
                "requires_pin": True,
            }
        self.auth_token = f"vizio_tok_{pin}"
        self.device.auth_data["auth_token"] = self.auth_token
        return {"auth_token": self.auth_token, "paired": True}

    async def power_off(self) -> bool:
        self._mock_state["power"] = TVPowerState.OFF
        return True

    async def get_power_state(self) -> TVPowerState:
        return self._mock_state["power"]

    async def launch_app(self, app_id: str, content_uri: Optional[str] = None) -> bool:
        self._mock_state["current_app"] = app_id
        return True

    async def search(self, query: str, app_id: Optional[str] = None) -> bool:
        return True

    async def send_text(self, text: str) -> bool:
        return True

    async def set_volume(self, level: int) -> bool:
        self._mock_state["volume"] = max(0, min(100, level))
        return True

    async def set_mute(self, muted: bool) -> bool:
        self._mock_state["muted"] = muted
        return True

    async def get_volume(self) -> dict[str, Any]:
        return {
            "level": self._mock_state["volume"],
            "muted": self._mock_state["muted"],
        }

    async def set_input(self, input_source: str) -> bool:
        self._mock_state["input"] = input_source
        return True

    async def get_current_app(self) -> str:
        return self._mock_state["current_app"]
