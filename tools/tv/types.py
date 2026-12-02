"""BTIE (Beam Television Interface Engine) Core Types and Enums."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class TVBrand(str, Enum):
    LG_WEBOS = "lg_webos"
    SAMSUNG_TIZEN = "samsung_tizen"
    ANDROID_TV = "android_tv"
    ROKU = "roku"
    VIZIO = "vizio"

    @classmethod
    def from_string(cls, value: str) -> "TVBrand":
        normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
        if "lg" in normalized or "webos" in normalized:
            return cls.LG_WEBOS
        if "samsung" in normalized or "tizen" in normalized:
            return cls.SAMSUNG_TIZEN
        if "roku" in normalized:
            return cls.ROKU
        if "vizio" in normalized or "smartcast" in normalized:
            return cls.VIZIO
        if any(b in normalized for b in [
            "android", "google", "sony", "bravia", "shield", "chromecast",
            "tcl", "hisense", "xiaomi", "mi_tv", "oneplus", "philips",
            "panasonic", "sharp", "toshiba", "nvidia"
        ]):
            return cls.ANDROID_TV
        raise ValueError(f"Unknown TV brand: {value}. Supported brands: lg_webos, samsung_tizen, android_tv, roku, vizio")

    @property
    def display_name(self) -> str:
        names = {
            self.LG_WEBOS: "LG Smart TV (webOS)",
            self.SAMSUNG_TIZEN: "Samsung Smart TV (Tizen)",
            self.ANDROID_TV: "Android TV / Google TV",
            self.ROKU: "Roku OS",
            self.VIZIO: "Vizio SmartCast",
        }
        return names.get(self, self.value)


class TVPowerState(str, Enum):
    ON = "on"
    OFF = "off"
    STANDBY = "standby"
    UNKNOWN = "unknown"


@dataclass
class TVDevice:
    id: str
    brand: TVBrand
    name: str
    ip: str
    mac: str = ""
    port: int = 0
    room: str = "living_room"
    auth_data: Dict[str, Any] = field(default_factory=dict)
    model: str = ""
    last_seen: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["brand"] = self.brand.value
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TVDevice":
        brand_raw = data.get("brand", "android_tv")
        brand = TVBrand.from_string(brand_raw) if isinstance(brand_raw, str) else brand_raw
        return cls(
            id=data["id"],
            brand=brand,
            name=data.get("name", data["id"]),
            ip=data.get("ip", ""),
            mac=data.get("mac", ""),
            port=data.get("port", 0),
            room=data.get("room", "living_room"),
            auth_data=data.get("auth_data", {}),
            model=data.get("model", ""),
            last_seen=data.get("last_seen", time.time()),
        )


@dataclass
class TVExecutionResult:
    success: bool
    action: str
    device_id: str
    message: str
    details: Dict[str, Any] = field(default_factory=dict)
    verified: bool = False
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
