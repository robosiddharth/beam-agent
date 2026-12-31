"""BTIE Television Interface REST API routes for Beam.

Provides HTTP endpoints for the frontend desktop app and external callers to:
- Browse supported smart TV brand/OS catalog
- Discover smart TVs on the local network via mDNS/SSDP
- Pair TVs with PIN / on-screen prompt authentication
- Manage paired devices stored in the device vault
- Dispatch high-level intent actions (power, deep link, in-app search, volume, input)
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/tv", tags=["tv"])


def get_tv_engine():
    """Defer driver imports until a TV operation actually needs them."""
    from tools.tv.engine import get_tv_engine as resolve_engine

    return resolve_engine()


class PairTVPayload(BaseModel):
    device: str = Field(..., description="TV IP address or discovered device ID")
    pin: Optional[str] = Field(None, description="Optional PIN displayed on TV screen")
    brand: Optional[str] = Field(None, description="TV brand / protocol (e.g. lg_webos, samsung_tizen, android_tv, roku, vizio)")
    name: Optional[str] = Field(None, description="Friendly name (e.g. 'Living Room LG OLED')")
    room: str = Field("living_room", description="Room name (e.g. 'living_room', 'bedroom')")


class SetActivePayload(BaseModel):
    device_id: str = Field(..., description="Device ID to set as active default")


class ActionPayload(BaseModel):
    action: str = Field(..., description="Action name: power, play, search, volume, input, status")
    device: Optional[str] = Field(None, description="Target TV device ID or name. If omitted, uses active TV.")
    state: Optional[str] = Field(None, description="Power state: 'on' or 'off'")
    title_or_link: Optional[str] = Field(None, description="Title or deep link URL to play")
    app: Optional[str] = Field(None, description="Target app hint: netflix, youtube, spotify, prime, etc.")
    query: Optional[str] = Field(None, description="Search query string")
    level: Optional[int] = Field(None, description="Volume level (0-100)")
    source: Optional[str] = Field(None, description="Input source name (e.g. HDMI 1, HDMI 2)")


@router.get("/status")
def get_tv_status():
    """Returns BTIE engine status, active device, and paired device count."""
    engine = get_tv_engine()
    active = engine.vault.get_active_device()
    devices = engine.vault.list_devices()
    return {
        "engine": "BTIE",
        "active_device": active.to_dict() if active else None,
        "paired_devices_count": len(devices),
        "zero_dpad": True,
    }


@router.get("/catalog")
def get_tv_catalog():
    """Returns the commercial TV brand & model catalog with pairing instructions."""
    from tools.tv.catalog.models import SMART_TV_CATALOG

    catalog_list = []
    for key, entry in SMART_TV_CATALOG.items():
        catalog_list.append({
            "id": entry.id,
            "brand_name": entry.brand_name,
            "display_title": entry.display_title,
            "os_protocol": entry.os_protocol.value,
            "os_display_name": entry.os_display_name,
            "pairing_type": entry.pairing_type,
            "pairing_instructions": entry.pairing_instructions,
            "default_port": entry.default_port,
            "popular_models": entry.popular_models,
            "keywords": entry.keywords,
            "badge_color": entry.badge_color,
        })
    return {"catalog": catalog_list}


@router.get("/devices")
def list_paired_devices():
    """Returns all paired TV devices stored in the vault."""
    engine = get_tv_engine()
    devices = engine.vault.list_devices()
    active = engine.vault.get_active_device()
    active_id = active.id if active else None
    result = []
    for dev in devices:
        d = dev.to_dict()
        d["is_active"] = (dev.id == active_id)
        # do not leak sensitive auth credentials in GET list
        d.pop("auth_data", None)
        result.append(d)
    return {"devices": result, "active_id": active_id}


@router.post("/discover")
async def discover_tvs(timeout: float = Query(4.0, ge=1.0, le=15.0, description="Scan timeout in seconds")):
    """Scan local Wi-Fi / Ethernet network for smart TVs via mDNS and SSDP."""
    engine = await asyncio.to_thread(get_tv_engine)
    devices = await asyncio.to_thread(engine.discover_tvs, timeout=timeout)
    return {
        "count": len(devices),
        "devices": [dev.to_dict() for dev in devices],
    }


@router.post("/pair")
async def pair_tv(payload: PairTVPayload):
    """Pair a TV device with mutual handshake or PIN verification."""
    engine = await asyncio.to_thread(get_tv_engine)
    res = await engine.pair_tv(
        device_id_or_ip=payload.device,
        brand=payload.brand,
        pin=payload.pin,
        name=payload.name,
        room=payload.room,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.to_dict())
    return res.to_dict()



@router.post("/devices/active")
def set_active_tv(payload: SetActivePayload):
    """Sets a device as the active default TV."""
    engine = get_tv_engine()
    success = engine.vault.set_active_device(payload.device_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Device {payload.device_id} not found in vault")
    return {"success": True, "active_id": payload.device_id}


@router.delete("/devices/{device_id}")
def remove_tv(device_id: str):
    """Unpairs and removes a TV device from the vault."""
    engine = get_tv_engine()
    removed = engine.vault.remove_device(device_id)
    if not removed:
        raise HTTPException(status_code=404, detail=f"Device {device_id} not found in vault")
    return {"success": True, "removed_id": device_id}


@router.post("/action")
async def dispatch_tv_action(payload: ActionPayload):
    """Executes a high-level intent action on the target TV."""
    engine = await asyncio.to_thread(get_tv_engine)
    act = payload.action.strip().lower()

    if act == "power":
        state = (payload.state or "on").strip().lower()
        res = await engine.power(state=state, device_query=payload.device)
    elif act == "play":
        if not payload.title_or_link:
            raise HTTPException(status_code=400, detail="'title_or_link' is required for play action")
        res = await engine.play(
            title_or_link=payload.title_or_link,
            platform_hint=payload.app,
            device_query=payload.device,
        )
    elif act == "search":
        if not payload.query:
            raise HTTPException(status_code=400, detail="'query' is required for search action")
        res = await engine.search(
            query=payload.query,
            app_hint=payload.app,
            device_query=payload.device,
        )
    elif act == "volume":
        res = await engine.volume(
            level=payload.level,
            device_query=payload.device,
        )
    elif act == "input":
        if not payload.source:
            raise HTTPException(status_code=400, detail="'source' is required for input action")
        res = await engine.set_input(
            input_source=payload.source,
            device_query=payload.device,
        )
    elif act == "status":
        res = await engine.status(device_query=payload.device)
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown TV action '{payload.action}'. Supported: power, play, search, volume, input, status",
        )

    return res.to_dict()


# Tools API router alias: maps /api/tools/tv/* identically to /api/tv/*
tools_router = APIRouter(prefix="/api/tools/tv", tags=["tv"])
for _r in router.routes:
    _rel_path = _r.path.removeprefix("/api/tv")
    tools_router.add_api_route(
        _rel_path,
        _r.endpoint,
        methods=_r.methods,
        response_model=getattr(_r, "response_model", None),
        status_code=getattr(_r, "status_code", 200),
        tags=_r.tags,
        summary=getattr(_r, "summary", None),
        description=getattr(_r, "description", None),
    )

