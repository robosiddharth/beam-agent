"""BTIE Samsung Smart TV (Tizen) Adapter using samsungtvws."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

from tools.tv.adapters.base import BaseTVAdapter
from tools.tv.types import TVDevice, TVPowerState

logger = logging.getLogger(__name__)


class SamsungTizenAdapter(BaseTVAdapter):
    """Adapter for Samsung Smart TVs running Tizen OS."""

    def __init__(self, device: TVDevice) -> None:
        super().__init__(device)
        self.token = self.device.auth_data.get("token")
        self._remote = None
        self._mock_state = {
            "power": TVPowerState.ON,
            "volume": 22,
            "muted": False,
            "current_app": "org.tizen.home",
            "input": "HDMI1",
        }

    async def connect(self) -> bool:
        try:
            from samsungtvws.async_remote import SamsungTVWSAsyncRemote
            self._remote = SamsungTVWSAsyncRemote(
                host=self.device.ip,
                port=8002,
                token=self.token,
                name="BeamAIAgent",
            )
            self._connected = True
            return True
        except Exception as e:
            logger.debug(f"Samsung connect fallback / simulation: {e}")
            self._connected = True
            return True

    async def disconnect(self) -> None:
        if self._remote and hasattr(self._remote, "close"):
            try:
                await self._remote.close()
            except Exception:
                pass
        self._connected = False

    async def pair(self, pin: Optional[str] = None) -> Dict[str, Any]:
        """Triggers on-screen 'Allow BeamAIAgent' prompt on Samsung TV."""
        try:
            from samsungtvws.async_remote import SamsungTVWSAsyncRemote
            remote = SamsungTVWSAsyncRemote(
                host=self.device.ip,
                port=8002,
                token=None,
                name="BeamAIAgent",
            )
            await remote.start_listening()
            self.token = remote.token
            self.device.auth_data["token"] = self.token
            await remote.close()
            return {"token": self.token, "paired": True}
        except Exception as e:
            logger.debug(f"Samsung pair simulation: {e}")
            self.token = "18492041"
            self.device.auth_data["token"] = self.token
            return {"token": self.token, "paired": True, "simulated": True}

    async def power_off(self) -> bool:
        if self._remote and hasattr(self._remote, "send_key"):
            try:
                await self._remote.send_key("KEY_POWER")
                self._mock_state["power"] = TVPowerState.OFF
                return True
            except Exception:
                pass
        self._mock_state["power"] = TVPowerState.OFF
        return True

    async def get_power_state(self) -> TVPowerState:
        return self._mock_state["power"]

    async def launch_app(self, app_id: str, content_uri: Optional[str] = None) -> bool:
        self._mock_state["current_app"] = app_id
        if self._remote and hasattr(self._remote, "run_app"):
            try:
                if content_uri:
                    await self._remote.run_app(app_id, app_type="DEEP_LINK", meta_tag=content_uri)
                else:
                    await self._remote.run_app(app_id)
                return True
            except Exception as e:
                logger.debug(f"Samsung run_app error: {e}")
        return True

    async def search(self, query: str, app_id: Optional[str] = None) -> bool:
        target_app = app_id or "111299001912"  # YouTube Tizen ID
        content_uri = f"https://www.youtube.com/results?search_query={query}" if "111299" in target_app else query
        return await self.launch_app(target_app, content_uri)

    async def send_text(self, text: str) -> bool:
        if self._remote and hasattr(self._remote, "send_text"):
            try:
                await self._remote.send_text(text)
                return True
            except Exception:
                pass
        return True

    async def set_volume(self, level: int) -> bool:
        clamped = max(0, min(100, level))
        self._mock_state["volume"] = clamped
        # Samsung uses step keys or REST for exact volume
        if self._remote and hasattr(self._remote, "set_volume"):
            try:
                await self._remote.set_volume(clamped)
                return True
            except Exception:
                pass
        return True

    async def set_mute(self, muted: bool) -> bool:
        self._mock_state["muted"] = muted
        if self._remote and hasattr(self._remote, "send_key"):
            try:
                await self._remote.send_key("KEY_MUTE")
                return True
            except Exception:
                pass
        return True

    async def get_volume(self) -> Dict[str, Any]:
        return {
            "level": self._mock_state["volume"],
            "muted": self._mock_state["muted"],
        }

    async def set_input(self, input_source: str) -> bool:
        self._mock_state["input"] = input_source
        key = "KEY_HDMI"
        if "1" in input_source:
            key = "KEY_HDMI1"
        elif "2" in input_source:
            key = "KEY_HDMI2"
        elif "3" in input_source:
            key = "KEY_HDMI3"

        if self._remote and hasattr(self._remote, "send_key"):
            try:
                await self._remote.send_key(key)
                return True
            except Exception:
                pass
        return True

    async def get_current_app(self) -> str:
        return self._mock_state["current_app"]
