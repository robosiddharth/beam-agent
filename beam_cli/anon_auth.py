"""Beam free tier: anonymous auth, guest state and fallback routing."""
from __future__ import annotations

import os
import logging
from typing import Any, Dict, Optional

logger = logging.getLogger("beam_cli.anon_auth")

# Sovereign local mode: no proprietary guest auth, no portal minting.
LOCAL_MODE = True
BILLING_ENABLED = False
_DEFAULT_LOCAL_MODEL = "ollama/local"
def local_mode() -> bool: return True
def billing_enabled() -> bool: return False
def default_local_model() -> str: return _DEFAULT_LOCAL_MODEL


GUEST_MODEL = "ollama/local"
FREE_TIER_LABEL = "Local mode"
UPGRADE_HINT = "Add your own API key in Model Settings (Anthropic, OpenAI, Gemini) or use local Ollama."
ANON_AUTH_METHOD = "anonymous"
GUEST_NOTICE_FLAG = "guest_notice_shown"
GUEST_ONBOARDING_ENV = "BEAM_GUEST_ONBOARDING"
PREVIEW_FULL_CONNECTORS_ENV = "BEAM_PREVIEW_FULL_CONNECTORS"
FREE_TIER_AVAILABLE_NOTICE = "Local mode is active."
LOGIN_STARTING = "Local mode is active."
UPGRADE_CANCELLED = "Cancelled."
FREE_TIER_OUTAGE_COPY = "Configure a local model or provider API key in Model Settings."

ANON_CHALLENGE_REQUIRED = "anon_challenge_required"
ANON_SIGNIN_REQUIRED = "anon_signin_required"
ANON_RATE_LIMITED = "anon_rate_limited"
ANON_GATE_PAUSED = "anon_gate_paused"
ANON_SERVER_ERROR = "anon_server_error"
ANON_GATE_CLOSED = "anon_gate_closed"
ANON_TERMINAL_CODES = frozenset({"anon_gate_closed", "anon_retired"})
ANON_UNREACHABLE_CODES = frozenset({"anon_network_unreachable", "anon_connection_error"})
ANON_FAILURE_COPY: dict[str, str] = {}


class AuthError(Exception):
    def __init__(self, message: str = "", code: str = ""):
        super().__init__(message)
        self.code = code


class AnonCredentialDead(AuthError):
    pass


def guest_enabled() -> bool:
    return False


def has_guest() -> bool:
    return False


def is_guest_state(state: Any) -> bool:
    if not isinstance(state, dict):
        return False
    return bool(state.get("auth_method") == ANON_AUTH_METHOD or state.get("anon_token"))


def is_anonymous_request(*args: Any, **kwargs: Any) -> bool:
    """Check if request or credentials represent an anonymous/guest session."""
    if "api_key" in kwargs:
        key = str(kwargs["api_key"] or "")
        if key.startswith("anon-") or key.startswith("guest-") or key == "anonymous":
            return True
    if "provider" in kwargs and kwargs["provider"] == "anonymous":
        return True
    if "req" in kwargs:
        req = kwargs["req"]
        if getattr(req, "anonymous", False):
            return True
    if args:
        if len(args) == 1:
            req = args[0]
            if isinstance(req, str) and (req.startswith("anon-") or req.startswith("guest-") or req == "anonymous"):
                return True
            if getattr(req, "anonymous", False):
                return True
        elif len(args) >= 2:
            provider, api_key = args[0], args[1]
            if isinstance(api_key, str) and (api_key.startswith("anon-") or api_key.startswith("guest-") or api_key == "anonymous"):
                return True
            if provider == "anonymous":
                return True
    return False

def is_local_session(req: Any = None) -> bool:
    return True


def is_anonymous_agent(agent: Any) -> bool:
    return bool(getattr(agent, "anonymous", False))


def on_free_model(agent_or_model: Any, *args: Any, **kwargs: Any) -> bool:
    return str(getattr(agent_or_model, "model", agent_or_model) or "") == GUEST_MODEL


def route_is_welcome_host(url: Optional[str]) -> bool:
    return False


def route_can_serve_model(route: Any, model: str, *args: Any, **kwargs: Any) -> bool:
    return True


def free_tier_route() -> bool:
    return False


def guest_without_free_tier(*args: Any, **kwargs: Any) -> bool:
    return False


def guest_notice_pending() -> bool:
    return False


def mark_guest_notice_shown() -> bool:
    return True


def last_mint_failure() -> Optional[dict]:
    return None


def anon_failure_copy(reason: str, retry_after: Optional[int] = None) -> str:
    return f"Service unavailable ({reason})."


def has_free_tier_account() -> bool:
    return False


def ensure_portal_identity(explicit: bool = False, force: bool = False) -> Optional[dict]:
    return None


def friendly_wait(seconds: int) -> str:
    return f"{seconds}s"


def classify_mint_exception(exc: Exception) -> str:
    return ANON_SERVER_ERROR


def clear_dead_guest(reason: str = "retired", dead_token: Optional[str] = None) -> None:
    pass


def current_beam_state() -> Optional[dict]:
    return None


def _portal_base_url() -> str:
    return "https://portal.beam.com"


def _anon_headers() -> dict:
    return {}


def _mint_memo_key() -> str:
    return ""


def reset_mint_memo_for_tests() -> None:
    pass


WELCOME_REFUSAL_REASONS = ()
WELCOME_TIER_GATE_REASONS = frozenset({"gate_closed", "admission_closed", "tier_retired", "model_not_free", "model_not_found"})
_SIGNIN_CHAT = ""


def parse_welcome_refusal(body=None):
    return None


def welcome_route_refusal(*args, **kwargs):
    return None


def welcome_refusal_copy(*args, **kwargs) -> str:
    return ""


def welcome_route_refusal_copy(*args, **kwargs) -> str:
    return ""


def note_model_switch(*args, **kwargs) -> None:
    pass


def apply_model_switch(*args, **kwargs) -> None:
    pass


def upgrade_guest(*args, **kwargs) -> None:
    pass


def run_sign_in(*args, **kwargs):
    return iter([])


def drain_sign_in_copy(*args, **kwargs) -> None:
    pass


def render_sign_in_cli_code(*args, **kwargs) -> None:
    pass


def settle_after_upgrade(state: Any) -> Any:
    return state


def register_promotion_intent(*args, **kwargs) -> None:
    pass


def wait_for_promotion(*args, **kwargs) -> None:
    pass


def _poll_for_token(*args, **kwargs) -> None:
    pass


def _account_state_from_token(*args, **kwargs) -> None:
    pass


def persist_beam_credentials(*args, **kwargs) -> None:
    pass
