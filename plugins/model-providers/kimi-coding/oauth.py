"""Kimi Coding device-code OAuth login and token refresh (auth.kimi.com)."""

from __future__ import annotations

import logging
import os
import platform
import socket
import time
import uuid
import webbrowser
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlencode

import httpx

from beam_constants import get_beam_home

logger = logging.getLogger(__name__)

KIMI_DEVICE_CODE_URL = "https://auth.kimi.com/api/oauth/device_authorization"
KIMI_TOKEN_URL = "https://auth.kimi.com/api/oauth/token"
KIMI_CODING_BASE_URL = "https://api.kimi.com/coding/v1"
_DEVICE_CODE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
_CLIENT_ID_ENV = "KIMI_CODING_OAUTH_CLIENT_ID"


def get_kimi_oauth_client_id(explicit: str | None = None) -> str:
    """Resolve Kimi Coding OAuth client_id from env/secret scope (no hardcoded secret)."""
    if explicit and explicit.strip():
        return explicit.strip()
    try:
        from agent.secret_scope import get_secret
        val = (get_secret(_CLIENT_ID_ENV) or "").strip()
    except (ImportError, RuntimeError):
        val = (os.environ.get(_CLIENT_ID_ENV) or "").strip()
    if not val:
        raise RuntimeError(
            f"Missing {_CLIENT_ID_ENV}; set it in your environment or use an API key for kimi-coding."
        )
    return val


def _sanitize_header(value: Any, fallback: str = "unknown") -> str:
    text = str(value or "").strip()
    cleaned = "".join(ch for ch in text if 0x20 <= ord(ch) <= 0x7E).strip()
    return cleaned or fallback


def get_kimi_device_id() -> str:
    """Return a stable per-profile device_id persisted under get_beam_home()."""
    configured = (os.environ.get("KIMI_CODING_DEVICE_ID") or "").strip()
    if configured:
        return configured
    device_path: Path = get_beam_home() / "kimi-coding-device-id"
    try:
        if device_path.exists():
            existing = device_path.read_text(encoding="utf-8-sig").strip()
            if existing:
                return existing
        device_path.parent.mkdir(parents=True, exist_ok=True)
        device_id = str(uuid.uuid4())
        device_path.write_text(device_id, encoding="utf-8")
        return device_id
    except (OSError, ValueError) as exc:
        logger.debug("Could not persist Kimi device id: %s", exc)
        return str(uuid.uuid4())


def build_kimi_oauth_headers(device_id: str | None = None) -> dict[str, str]:
    """Build X-Msh-* device identity headers expected by auth.kimi.com."""
    did = device_id or get_kimi_device_id()
    sys_name = platform.system() or "Unknown"
    rel = platform.release() or "0"
    arch = platform.machine() or "unknown"
    return {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "X-Msh-Platform": "kimi_code_cli",
        "X-Msh-Version": "2.1.1",
        "X-Msh-Device-Name": _sanitize_header(socket.gethostname()),
        "X-Msh-Device-Model": _sanitize_header(f"{sys_name} {rel} {arch}"),
        "X-Msh-Os-Version": _sanitize_header(rel),
        "X-Msh-Device-Id": _sanitize_header(did),
    }


def kimi_device_code_login(
    *,
    client_id: str | None = None,
    open_browser: bool = True,
    timeout_seconds: float = 300.0,
) -> dict[str, Any]:
    """Run RFC 8628 device-code OAuth against auth.kimi.com."""
    cid = get_kimi_oauth_client_id(client_id)
    device_id = get_kimi_device_id()
    headers = build_kimi_oauth_headers(device_id)

    with httpx.Client(timeout=20.0) as client:
        dc_resp = client.post(KIMI_DEVICE_CODE_URL, headers=headers, content=urlencode({"client_id": cid}))
        dc_resp.raise_for_status()
        dc_data = dc_resp.json()
        device_code = dc_data.get("device_code")
        verify_url = dc_data.get("verification_uri_complete") or dc_data.get("verification_uri") or ""
        if not device_code:
            raise RuntimeError("Kimi device authorization response missing device_code")
        if open_browser and verify_url:
            try:
                webbrowser.open(verify_url)
            except (OSError, webbrowser.Error) as exc:
                logger.debug("Could not open browser for Kimi OAuth: %s", exc)

        interval = float(dc_data.get("interval") or 5)
        deadline = time.monotonic() + min(float(dc_data.get("expires_in") or timeout_seconds), timeout_seconds)
        while time.monotonic() < deadline:
            tok_resp = client.post(
                KIMI_TOKEN_URL,
                headers=headers,
                content=urlencode({
                    "client_id": cid,
                    "device_code": device_code,
                    "grant_type": _DEVICE_CODE_GRANT,
                }),
            )
            if tok_resp.status_code == 200:
                tok = tok_resp.json()
                expires_in = tok.get("expires_in")
                expires_at = (time.time() + float(expires_in)) if expires_in else None
                return {
                    "access_token": tok["access_token"],
                    "refresh_token": tok.get("refresh_token"),
                    "expires_at": expires_at,
                    "base_url": KIMI_CODING_BASE_URL,
                    "device_id": device_id,
                    "client_id": cid,
                }
            err_body = tok_resp.json() if tok_resp.headers.get("content-type", "").startswith("application/json") else {}
            err_code = err_body.get("error")
            if err_code == "slow_down":
                interval += 5.0
            elif err_code not in ("authorization_pending", None):
                raise RuntimeError(f"Kimi OAuth token error: {err_code}")
            time.sleep(interval)

    raise TimeoutError("Timed out waiting for Kimi Coding OAuth authorization")


def refresh_kimi_credential(entry: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """Refresh a pooled Kimi Coding OAuth credential using auth.kimi.com."""
    refresh_token = str(entry.get("refresh_token") or "").strip()
    if not refresh_token:
        return None
    cid = get_kimi_oauth_client_id(entry.get("client_id"))
    device_id = str(entry.get("device_id") or "").strip() or get_kimi_device_id()
    headers = build_kimi_oauth_headers(device_id)

    with httpx.Client(timeout=20.0) as client:
        resp = client.post(
            KIMI_TOKEN_URL,
            headers=headers,
            content=urlencode({
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": cid,
            }),
        )
        resp.raise_for_status()
        tok = resp.json()
    expires_in = tok.get("expires_in")
    return {
        "access_token": tok["access_token"],
        "refresh_token": tok.get("refresh_token") or refresh_token,
        "expires_at_ms": int((time.time() + float(expires_in)) * 1000) if expires_in else None,
    }
