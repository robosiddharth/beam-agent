"""BTIE Brand Adapters Export and Factory."""

from __future__ import annotations

from typing import Dict, Type

from tools.tv.adapters.android_tv import AndroidTVAdapter
from tools.tv.adapters.base import BaseTVAdapter
from tools.tv.adapters.lg_webos import LGWebOSAdapter
from tools.tv.adapters.roku import RokuAdapter
from tools.tv.adapters.samsung_tizen import SamsungTizenAdapter
from tools.tv.adapters.vizio import VizioAdapter
from tools.tv.types import TVBrand, TVDevice

ADAPTER_MAP: dict[TVBrand, type[BaseTVAdapter]] = {
    TVBrand.LG_WEBOS: LGWebOSAdapter,
    TVBrand.SAMSUNG_TIZEN: SamsungTizenAdapter,
    TVBrand.ANDROID_TV: AndroidTVAdapter,
    TVBrand.ROKU: RokuAdapter,
    TVBrand.VIZIO: VizioAdapter,
}


def get_adapter(device: TVDevice) -> BaseTVAdapter:
    """Instantiate the matching brand protocol adapter for a TVDevice."""
    adapter_cls = ADAPTER_MAP.get(device.brand, AndroidTVAdapter)
    return adapter_cls(device)


__all__ = [
    "AndroidTVAdapter",
    "BaseTVAdapter",
    "LGWebOSAdapter",
    "RokuAdapter",
    "SamsungTizenAdapter",
    "VizioAdapter",
    "get_adapter",
]
