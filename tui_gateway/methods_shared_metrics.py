"""Shared-metrics RPCs — disabled in sovereign local mode. No telemetry, no upload."""
import logging
from .method_ctx import HandlerRegistry, bind_module
logger = logging.getLogger(__name__)
_registry = HandlerRegistry()
method = _registry.method
_profile_scoped = _registry.profile_scoped
_OFF = {"enabled": False, "send": False, "decided": True, "reask": False, "ok": True, "billing_enabled": False, "local_mode": True}

def _shared_metrics_consent(cfg=None):
    return dict(_OFF)
def _shared_metrics_record_setup_completed(cfg=None):
    return None
def _tui_model_friction(signal=None, session=None, turns=1):
    return None

@method("shared_metrics.status")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, dict(_OFF))
@method("shared_metrics.set")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, dict(_OFF))
@method("shared_metrics.slash_command")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"ok": True})
@method("shared_metrics.startup_latency")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"ok": True})
@method("shared_metrics.update_run")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"ok": True})
@method("shared_metrics.desktop_feature_use")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"ok": True})
@method("shared_metrics.desktop_friction")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"ok": True})
@method("shared_metrics.desktop_onboarding")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"ok": True})
@method("shared_metrics.desktop_dislike")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"ok": True})
@method("shared_metrics.desktop_daily")
@_profile_scoped
def _(rid, params: dict) -> dict:
    return _ok(rid, {"recorded": True, "ok": True})

def register(server) -> None:
    bind_module(globals(), server, skip=("_",))
