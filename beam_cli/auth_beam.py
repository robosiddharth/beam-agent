"""Beam authentication client and compatibility helpers."""

from __future__ import annotations

import httpx
from typing import Any, Optional

from agent.secret_scope import get_secret
from beam_cli.auth import (
    resolve_beam_runtime_credentials,
    get_beam_auth_status,
    fetch_beam_models,
    _login_beam,
    _resolve_verify,
)


def _beam_http_client(timeout: float = 10.0, verify: Any = True) -> httpx.Client:
    """Return an httpx.Client configured with timeout and verification."""
    return httpx.Client(timeout=httpx.Timeout(timeout), verify=verify)


def _beam_inference_env_override() -> Optional[str]:
    return get_secret("BEAM_INFERENCE_BASE_URL")


def _beam_portal_env_override() -> Optional[str]:
    return get_secret("BEAM_PORTAL_BASE_URL")


def _refresh_access_token(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from beam_cli import auth as auth_mod
    if hasattr(auth_mod, "_refresh_access_token"):
        return auth_mod._refresh_access_token(*args, **kwargs)
    return {}
