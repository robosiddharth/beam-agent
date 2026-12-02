"""BTIE Base TV Adapter Protocol Contract."""

from __future__ import annotations

import abc
import asyncio
import logging
import socket
import time
from typing import Any, Dict, List, Optional

try:
    import wakeonlan  # type: ignore[import-not-found]
except ImportError:
    wakeonlan = None  # type: ignore[assignment]

from tools.tv.types import TVDevice, TVExecutionResult, TVPowerState

logger = logging.getLogger(__name__)


class BaseTVAdapter(abc.ABC):
    """Abstract protocol driver for a smart television."""

    def __init__(self, device: TVDevice) -> None:
        self.device = device
        self._connected = False

    @abc.abstractmethod
    async def connect(self) -> bool:
        """Establish network/session connection with TV."""
        ...

    @abc.abstractmethod
    async def disconnect(self) -> None:
        """Close connection."""
        ...

    @abc.abstractmethod
    async def pair(self, pin: Optional[str] = None) -> dict[str, Any]:
        """Perform one-time interactive pairing."""
        ...

    async def power_on(self, retries: int = 3, retry_delay: float = 0.1) -> bool:
        """Wake-on-LAN magic packet sequence + reachability polling."""
        if not self.device.mac:
            logger.warning(f"No MAC address registered for {self.device.id}; attempting direct wake command.")
            return await self._send_wake_key()

        clean_mac = self.device.mac.replace("-", ":")
        logger.info(f"Sending Wake-on-LAN magic packets to {clean_mac} for {self.device.name}")

        if wakeonlan is None:
            logger.warning(
                "wakeonlan package is not installed; skipping Wake-on-LAN magic packet for %s",
                self.device.name,
            )
        else:
            for i in range(retries):
                try:
                    if hasattr(wakeonlan, "wake"):
                        wakeonlan.wake(clean_mac)
                    else:
                        wakeonlan.send_magic_packet(clean_mac)
                except Exception as e:
                    logger.debug(f"Wakeonlan send error: {e}")
                if i < retries - 1:
                    await asyncio.sleep(retry_delay)

        # Poll socket briefly to check if TV network stack is responsive
        reachable = await self._poll_reachability(timeout=0.3)
        if reachable:
            await self._send_wake_key()

        # Update mock state if adapter maintains internal state
        if hasattr(self, "_mock_state"):
            self._mock_state["power"] = TVPowerState.ON
            return True

        if wakeonlan is None and not reachable:
            raise RuntimeError(
                f"Wake-on-LAN is unavailable for {self.device.name}: optional 'wakeonlan' package is not installed and TV is unreachable."
            )

        return True

    async def _poll_reachability(self, timeout: float = 4.0) -> bool:
        """Test if TV IP/port accepts TCP connections."""
        target_port = self.device.port or 80
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(0.5)
                res = sock.connect_ex((self.device.ip, target_port))
                sock.close()
                if res == 0:
                    return True
            except Exception:
                pass
            await asyncio.sleep(0.3)
        return False

    async def _send_wake_key(self) -> bool:
        """Optional hardware wake key fallback."""
        return True

    @abc.abstractmethod
    async def power_off(self) -> bool:
        """Power down the TV."""
        ...

    @abc.abstractmethod
    async def get_power_state(self) -> TVPowerState:
        """Report current power state."""
        ...

    @abc.abstractmethod
    async def launch_app(self, app_id: str, content_uri: Optional[str] = None) -> bool:
        """Directly launch an application or deep link."""
        ...

    @abc.abstractmethod
    async def search(self, query: str, app_id: Optional[str] = None) -> bool:
        """Perform zero D-pad in-app search."""
        ...

    @abc.abstractmethod
    async def send_text(self, text: str) -> bool:
        """Inject string directly into TV Input Method Editor (IME)."""
        ...

    @abc.abstractmethod
    async def set_volume(self, level: int) -> bool:
        """Set exact volume (0 to 100)."""
        ...

    @abc.abstractmethod
    async def set_mute(self, muted: bool) -> bool:
        """Set audio mute."""
        ...

    @abc.abstractmethod
    async def get_volume(self) -> dict[str, Any]:
        """Get volume level and mute status."""
        ...

    @abc.abstractmethod
    async def set_input(self, input_source: str) -> bool:
        """Switch video input (e.g. HDMI_1, HDMI_2)."""
        ...

    @abc.abstractmethod
    async def get_current_app(self) -> str:
        """Query foreground app ID for state verification."""
        ...
