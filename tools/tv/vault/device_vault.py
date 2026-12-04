"""BTIE Device Credential Vault for persistent Windows storage."""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

from tools.tv.types import TVBrand, TVDevice

logger = logging.getLogger(__name__)


def _get_default_vault_path() -> Path:
    beam_home = os.environ.get("BEAM_HOME") or os.environ.get("HERMES_HOME")
    if beam_home:
        return Path(beam_home) / "devices" / "tv_registry.json"
    try:
        from beam_constants import get_beam_home
        return Path(get_beam_home()) / "devices" / "tv_registry.json"
    except Exception:
        return Path.home() / ".beam" / "devices" / "tv_registry.json"


DEFAULT_VAULT_PATH = _get_default_vault_path()


class TVDeviceVault:
    """Manages persistent device registration, credentials, and selection."""

    def __init__(self, path: Optional[Path | str] = None) -> None:
        self.path = Path(path) if path else _get_default_vault_path()
        self._devices: dict[str, TVDevice] = {}
        self._active_device_id: Optional[str] = None
        self._load()

    def _ensure_dir(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            with open(self.path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            self._active_device_id = data.get("active_device_id")
            devices_data = data.get("devices", {})
            self._devices = {
                dev_id: TVDevice.from_dict(dev_dict)
                for dev_id, dev_dict in devices_data.items()
            }
        except Exception as e:
            logger.warning(f"Failed to load TV device vault from {self.path}: {e}")

    def save(self) -> None:
        self._ensure_dir()
        payload = {
            "active_device_id": self._active_device_id,
            "devices": {
                dev_id: device.to_dict()
                for dev_id, device in self._devices.items()
            },
        }
        # Atomic file write to avoid corruption on Windows
        with tempfile.NamedTemporaryFile("w", dir=self.path.parent, delete=False, encoding="utf-8") as tf:
            json.dump(payload, tf, indent=2)
            temp_path = tf.name

        shutil.move(temp_path, self.path)

    def register_device(self, device: TVDevice, set_active: bool = True) -> TVDevice:
        self._devices[device.id] = device
        if set_active or not self._active_device_id:
            self._active_device_id = device.id
        self.save()
        logger.info(f"Registered TV device: {device.id} ({device.name})")
        return device

    def remove_device(self, device_id: str) -> bool:
        if device_id in self._devices:
            del self._devices[device_id]
            if self._active_device_id == device_id:
                self._active_device_id = next(iter(self._devices.keys()), None)
            self.save()
            return True
        return False

    def get_device(self, device_id: str) -> Optional[TVDevice]:
        return self._devices.get(device_id)

    def get_active_device(self) -> Optional[TVDevice]:
        if self._active_device_id and self._active_device_id in self._devices:
            return self._devices[self._active_device_id]
        if self._devices:
            return next(iter(self._devices.values()))
        return None

    def set_active_device(self, device_id: str) -> bool:
        if device_id in self._devices:
            self._active_device_id = device_id
            self.save()
            return True
        return False

    def list_devices(self) -> list[TVDevice]:
        return list(self._devices.values())

    def find_device(self, query: str) -> Optional[TVDevice]:
        """Fuzzy match device by ID, IP, name, room, or brand."""
        if not query:
            return self.get_active_device()

        q = query.strip().lower()

        # Direct ID match
        if q in self._devices:
            return self._devices[q]

        # Exact IP match
        for dev in self._devices.values():
            if dev.ip and dev.ip.strip() == query.strip():
                return dev

        # Name or room exact match
        for dev in self._devices.values():
            if dev.name.lower() == q or dev.room.lower() == q:
                return dev

        # Substring match
        for dev in self._devices.values():
            if q in dev.name.lower() or q in dev.room.lower() or q in dev.id.lower():
                return dev

        # Brand match
        for dev in self._devices.values():
            if dev.brand and q in dev.brand.value.lower():
                return dev

        return None
