"""Generic managed-tool gateway helpers for vendor passthroughs."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Callable, Optional

from beam_constants import get_beam_home
from tools.tool_backend_helpers import managed_beam_tools_enabled

logger = logging.getLogger(__name__)

_DEFAULT_TOOL_GATEWAY_SCHEME = "https"
_BEAM_ACCESS_TOKEN_REFRESH_SKEW_SECONDS = 120


@dataclass(frozen=True)
class ManagedToolGatewayConfig:
    vendor: str
    gateway_origin: str
    beam_user_token: str
    managed_mode: bool


def _clean(value: object) -> Optional[str]:
    """*value* stripped when it is a non-blank string, else None."""
    return value.strip() if isinstance(value, str) and value.strip() else None


def auth_json_path():
    """Return the auth store path, respecting home overrides."""
    return get_beam_home() / "auth.json"


def _read_beam_provider_state() -> Optional[dict]:
    """The profile's Beam state, or None."""
    try:
        from beam_cli.auth import get_provider_auth_state

        beam_provider = get_provider_auth_state("beam")
        if not isinstance(beam_provider, dict):
            return None
        return beam_provider
    except Exception:
        return None


def _read_user_token_override() -> Optional[str]:
    """Read the TOOL_GATEWAY_USER_TOKEN override through the secret scope."""
    from agent.secret_scope import UnscopedSecretError, get_secret

    try:
        explicit = get_secret("TOOL_GATEWAY_USER_TOKEN")
    except UnscopedSecretError:
        explicit = os.getenv("TOOL_GATEWAY_USER_TOKEN")
    return _clean(explicit)


def _token_is_fresh(state: dict, skew_seconds: int = _BEAM_ACCESS_TOKEN_REFRESH_SKEW_SECONDS) -> bool:
    if not isinstance(state, dict):
        return False
    token = state.get("access_token")
    if not token or not isinstance(token, str):
        return False
    expires_at = state.get("expires_at")
    if not expires_at:
        return True
    try:
        from datetime import datetime, UTC
        now_dt = datetime.now(UTC)
        if isinstance(expires_at, (int, float)):
            exp_dt = datetime.fromtimestamp(expires_at, tz=UTC)
        else:
            exp_str = str(expires_at).replace("Z", "+00:00")
            exp_dt = datetime.fromisoformat(exp_str)
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=UTC)
        return exp_dt.timestamp() - now_dt.timestamp() > skew_seconds
    except Exception:
        return False


def _is_guest_allowed(state: dict) -> bool:
    if state.get("auth_method") == "anonymous":
        try:
            from beam_cli.config import load_config
            cfg = load_config() or {}
            beam_cfg = cfg.get("beam") or {}
            if beam_cfg.get("guest") is False:
                return False
        except Exception:
            pass
    return True


def peek_beam_access_token() -> Optional[str]:
    """Cheap token probe: env override or cached auth-store token, no expiry check and no network."""
    if explicit := _read_user_token_override():
        return explicit
    state = _read_beam_provider_state() or {}
    if not _is_guest_allowed(state):
        return None
    return _clean(state.get("access_token"))


def read_beam_access_token() -> Optional[str]:
    """Read an OAuth access token from auth store or env override."""
    if explicit := _read_user_token_override():
        return explicit
    beam_provider = _read_beam_provider_state() or {}
    if not beam_provider or not _is_guest_allowed(beam_provider):
        return None
    if _token_is_fresh(beam_provider, skew_seconds=_BEAM_ACCESS_TOKEN_REFRESH_SKEW_SECONDS):
        return _clean(beam_provider.get("access_token"))
    try:
        from beam_cli.auth import resolve_beam_access_token

        if refreshed_token := _clean(resolve_beam_access_token(refresh_skew_seconds=_BEAM_ACCESS_TOKEN_REFRESH_SKEW_SECONDS)):
            return refreshed_token
    except Exception as exc:
        logger.debug("Access token refresh failed: %s", exc)
    return _clean(beam_provider.get("access_token"))


def _replace_dead_guest_token(dead_state: dict, code: str = "anon_credential_dead") -> Optional[str]:
    return None


def get_tool_gateway_scheme() -> str:
    """Return configured shared gateway URL scheme."""
    scheme = os.getenv("TOOL_GATEWAY_SCHEME", "").strip().lower() or _DEFAULT_TOOL_GATEWAY_SCHEME
    if scheme not in {"http", "https"}:
        raise ValueError("TOOL_GATEWAY_SCHEME must be 'http' or 'https'")
    return scheme


def build_vendor_gateway_url(vendor: str) -> Optional[str]:
    """Return the gateway origin for a specific vendor, or None if no custom gateway URL is configured."""
    if explicit_vendor_url := os.getenv(f"{vendor.upper().replace('-', '_')}_GATEWAY_URL", "").strip().rstrip("/"):
        return explicit_vendor_url
    if shared_domain := os.getenv("TOOL_GATEWAY_DOMAIN", "").strip().strip("/"):
        return f"{get_tool_gateway_scheme()}://{vendor}-gateway.{shared_domain}"
    return None


def _vendor_gateway(vendor: str, gateway_builder, token_reader) -> Optional[ManagedToolGatewayConfig]:
    builder = gateway_builder or build_vendor_gateway_url
    gateway_origin = builder(vendor)
    if not gateway_origin:
        return None
    reader = token_reader or read_beam_access_token
    beam_user_token = reader()
    if not beam_user_token:
        return None
    return ManagedToolGatewayConfig(vendor=vendor, gateway_origin=gateway_origin, beam_user_token=beam_user_token, managed_mode=True)


def resolve_managed_tool_gateway(
    vendor: str, gateway_builder: Optional[Callable[[str], Optional[str]]] = None,
    token_reader: Optional[Callable[[], Optional[str]]] = None) -> Optional[ManagedToolGatewayConfig]:
    """Resolve shared managed-tool gateway config for a vendor (entitled accounts only)."""
    if not managed_beam_tools_enabled():
        return None
    return _vendor_gateway(vendor, gateway_builder, token_reader)


def resolve_free_search_gateway(token_reader: Optional[Callable[[], Optional[str]]] = None) -> Optional[ManagedToolGatewayConfig]:
    """Free search gateway resolution. Returns None when no custom gateway URL is configured."""
    return _vendor_gateway("perplexity", None, token_reader)


def is_managed_tool_gateway_ready(
    vendor: str, gateway_builder: Optional[Callable[[str], Optional[str]]] = None,
    token_reader: Optional[Callable[[], Optional[str]]] = None) -> bool:
    """True when a gateway URL and a likely-usable token are present."""
    return resolve_managed_tool_gateway(vendor, gateway_builder=gateway_builder, token_reader=token_reader or peek_beam_access_token) is not None
