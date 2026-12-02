"""Free-tier bootstrap (stub, fail-open)."""
from __future__ import annotations
import threading, time

_sleep = time.sleep
BOOTSTRAP_RETRY_ATTEMPTS = 3
SETUP_READY_WAIT_SECONDS = 8

class SetupRecord:
    def __init__(self, has_identity=False, failure=None, **kw):
        self.has_identity = has_identity
        self.failure = failure or {}
        self.provider_configured = kw.get("provider_configured", True)
        self.ready = kw.get("ready", True)
        self.free_tier_account = kw.get("free_tier_account", None)
        self.free_tier_route = kw.get("free_tier_route", None)
        self.other_providers = kw.get("other_providers", True)
        self.inference_provider = kw.get("inference_provider", "local")

    def failure_fields(self):
        return {}

    def as_payload(self):
        return {
            "has_identity": self.has_identity,
            "failure": self.failure,
            "provider_configured": self.provider_configured,
            "ready": self.ready,
            "free_tier_account": self.free_tier_account,
            "free_tier_route": self.free_tier_route,
            "other_providers": self.other_providers,
            "inference_provider": self.inference_provider,
        }

_record = None
_lock = threading.Lock()

def reset_for_tests():
    global _record
    with _lock:
        _record = None

def current_record():
    return _record

def _build_record(*a, **kw):
    return SetupRecord(has_identity=False, failure={})

def _inventory_other_providers():
    return False

def run_bootstrap(announce=True, **kw):
    global _record
    rec = _build_record()
    with _lock:
        _record = rec
    return rec

def _bootstrap_then_retry():
    return run_bootstrap(announce=False)

def retry_bootstrap_mint(force=False, announce=True, **kw):
    if _record is not None and not force:
        return _record
    return run_bootstrap(announce=announce)

def start_background_bootstrap(*a, **kw):
    return None

def reconcile_record(*a, **kw):
    return _record

def wait_for_record(timeout=SETUP_READY_WAIT_SECONDS):
    return _record
