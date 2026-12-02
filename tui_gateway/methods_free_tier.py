"""Free-tier handlers — sovereign local mode. No guest minting, no portal."""
import logging
from .method_ctx import HandlerRegistry, bind_module
logger = logging.getLogger(__name__)
_registry = HandlerRegistry()
method = _registry.method
_profile_scoped = _registry.profile_scoped

LOCAL_STATUS = {"has_guest": False, "enabled": False, "available": False, "notice_pending": False,
                "model": "ollama/local", "label": "Local mode", "billing_enabled": False, "local_mode": True}

@method("free_tier.status")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, dict(LOCAL_STATUS))

@method("free_tier.provision")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"has_guest": False, "enabled": False, "billing_enabled": False, "local_mode": True})

@method("free_tier.ack_notice")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"acked": True})

@method("free_tier.claim_nudge")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"claimed": False})

@method("free_tier.challenge_result")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"accepted": False})

def register(server) -> None:
    bind_module(globals(), server, skip=("_",))
