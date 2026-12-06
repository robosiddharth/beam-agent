"""Beam authentication client and compatibility helpers."""

from __future__ import annotations

import logging
from urllib.parse import urlsplit
import httpx
from typing import Any, Optional

from agent.secret_scope import UnscopedSecretError, get_secret
from beam_cli.auth_constants import (
    DEFAULT_BEAM_INFERENCE_URL,
    DEFAULT_BEAM_PORTAL_URL,
    DEFAULT_BEAM_WELCOME_URL,
)
from beam_cli.auth import (
    resolve_beam_runtime_credentials,
    get_beam_auth_status,
    fetch_beam_models,
    _login_beam,
    _resolve_verify,
)

logger = logging.getLogger("beam_cli.auth")


def _beam_http_client(timeout: float = 10.0, verify: Any = True) -> httpx.Client:
    """Return an httpx.Client configured with timeout and verification."""
    return httpx.Client(timeout=httpx.Timeout(timeout), verify=verify)


def _beam_inference_env_override() -> Optional[str]:
    try:
        val = get_secret("BEAM_INFERENCE_BASE_URL")
    except UnscopedSecretError:
        return None
    return val.strip().rstrip("/") if isinstance(val, str) and val.strip() else None


def _beam_portal_env_override() -> Optional[str]:
    try:
        val = get_secret("BEAM_PORTAL_BASE_URL")
    except UnscopedSecretError:
        return None
    return val.strip().rstrip("/") if isinstance(val, str) and val.strip() else None


def _allowed_inference_hosts() -> set[str]:
    hosts: set[str] = set()
    for base in (DEFAULT_BEAM_INFERENCE_URL, DEFAULT_BEAM_WELCOME_URL):
        host = (urlsplit(base).hostname or "").lower()
        if host:
            hosts.add(host)
    override = _beam_inference_env_override()
    if isinstance(override, str) and override.strip():
        parts = urlsplit(override.strip())
        if parts.scheme == "https" and parts.hostname:
            hosts.add(parts.hostname.lower())
    return hosts


def _validate_beam_inference_url_from_network(url: Optional[str]) -> Optional[str]:
    if not isinstance(url, str):
        return None
    cleaned = url.strip().rstrip("/")
    if not cleaned:
        return None
    parts = urlsplit(cleaned)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or host not in _allowed_inference_hosts():
        logger.warning("Rejected untrusted Beam inference_base_url from network: %s", cleaned)
        return None
    return cleaned


def _healed_beam_inference_url(state: dict[str, Any]) -> str:
    validated = _validate_beam_inference_url_from_network(state.get("inference_base_url"))
    return validated or DEFAULT_BEAM_INFERENCE_URL


def _beam_effective_routing(state: dict[str, Any]) -> tuple[str, str, str, str]:
    portal_override = _beam_portal_env_override()
    portal = (
        portal_override.strip().rstrip("/")
        if isinstance(portal_override, str) and portal_override.strip()
        else str(state.get("portal_base_url") or DEFAULT_BEAM_PORTAL_URL).strip().rstrip("/")
    )
    stored_inference = _healed_beam_inference_url(state)
    inf_override = _beam_inference_env_override()
    effective = (
        inf_override.strip().rstrip("/")
        if isinstance(inf_override, str) and inf_override.strip()
        else stored_inference
    )
    return portal, stored_inference, effective, DEFAULT_BEAM_INFERENCE_URL


def _refresh_access_token(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from beam_cli import auth as auth_mod
    if hasattr(auth_mod, "_refresh_access_token"):
        return auth_mod._refresh_access_token(*args, **kwargs)
    return {}


def _beam_invoke_jwt_status(*args: Any, **kwargs: Any) -> Optional[str]:
    from beam_cli import auth as auth_mod
    if hasattr(auth_mod, "_beam_invoke_jwt_status"):
        return auth_mod._beam_invoke_jwt_status(*args, **kwargs)
    return None


def _assert_beam_inference_jwt_usable(*args: Any, **kwargs: Any) -> None:
    return None


def _select_beam_invoke_jwt(*args: Any, **kwargs: Any) -> Optional[str]:
    return None


def _write_shared_beam_state(*args: Any, **kwargs: Any) -> None:
    return None


def _sync_beam_pool_from_auth_store(*args: Any, **kwargs: Any) -> None:
    return None
