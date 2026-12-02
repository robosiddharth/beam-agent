"""Beam auth keepalive."""
from __future__ import annotations
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

from beam_cli.auth import get_provider_auth_state
from beam_cli.auth_beam import resolve_beam_runtime_credentials

BEAM_AUTH_KEEPALIVE_INTERVAL_SECONDS = 300
BEAM_AUTH_KEEPALIVE_INTERVAL_CONFIG_KEY = "beam_auth_keepalive_interval_seconds"
BEAM_INVOKE_JWT_MIN_TTL_SECONDS = 300
_keepalive_thread = None

def _beam_config():
    return {}

def _interval_seconds(explicit=None):
    if explicit is not None:
        return explicit
    try:
        v = _beam_config().get(BEAM_AUTH_KEEPALIVE_INTERVAL_CONFIG_KEY)
        if v is None:
            return BEAM_AUTH_KEEPALIVE_INTERVAL_SECONDS
        return int(v)
    except Exception:
        return BEAM_AUTH_KEEPALIVE_INTERVAL_SECONDS

def _tick_seconds(interval, lifetime):
    return max(60, min(interval, lifetime // 4 if lifetime else interval))

def _refresh_horizon_seconds(tick, min_ttl):
    return tick + min_ttl

def _is_anonymous():
    try:
        st = get_provider_auth_state("beam") or {}
        if st.get("auth_method") == "anonymous":
            return True
        tok = st.get("access_token") or ""
        if tok:
            import base64, json
            part = tok.split(".")[1]
            part += "=" * (-len(part) % 4)
            claims = json.loads(base64.urlsafe_b64decode(part))
            return str(claims.get("account_tier") or "").strip().lower() == "anonymous"
    except Exception:
        pass
    return False

def refresh_beam_auth_keepalive_once(timeout_seconds=15.0):
    scope_token = None
    try:
        from agent.secret_scope import is_multiplex_active, build_profile_secret_scope, set_secret_scope, reset_secret_scope
        if is_multiplex_active():
            beam_home = Path(os.environ.get("BEAM_HOME", Path.home() / ".beam"))
            scope = build_profile_secret_scope(beam_home)
            scope_token = set_secret_scope(scope, profile_home=str(beam_home))
    except Exception:
        pass

    try:
        try:
            from agent.credential_pool import load_pool
            pool = load_pool("beam")
            if pool and pool.has_credentials():
                try:
                    if hasattr(pool, "select"):
                        pool.select()
                    pool.try_refresh_current()
                    return True
                except Exception:
                    pass
        except Exception:
            pass
        try:
            st = get_provider_auth_state("beam") or {}
            if not st.get("access_token"):
                return False
        except Exception:
            return False
        try:
            resolve_beam_runtime_credentials(timeout_seconds=timeout_seconds)
            return True
        except Exception:
            return False
    finally:
        if scope_token is not None:
            try:
                from agent.secret_scope import reset_secret_scope
                reset_secret_scope(scope_token)
            except Exception:
                pass

def start_beam_auth_keepalive(interval_seconds=None):
    global _keepalive_thread
    secs = _interval_seconds(interval_seconds)
    if secs == 0:
        return None
    if _is_anonymous():
        return None
    if _keepalive_thread is not None and _keepalive_thread.is_alive():
        return _keepalive_thread
    def _run():
        while True:
            time.sleep(secs)
            refresh_beam_auth_keepalive_once()
    _keepalive_thread = threading.Thread(target=_run, name="beam-auth-keepalive", daemon=True)
    _keepalive_thread.start()
    return _keepalive_thread

def stop_beam_auth_keepalive():
    global _keepalive_thread
    _keepalive_thread = None
