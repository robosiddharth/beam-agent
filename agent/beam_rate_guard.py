"""Cross-session Beam Portal rate limit guard."""
from __future__ import annotations
import json, os, time
from pathlib import Path

def _beam_home():
    try:
        from beam_constants import get_beam_home
        return Path(get_beam_home())
    except Exception:
        return Path(os.environ.get("BEAM_HOME") or os.path.expanduser("~/.beam"))

def _state_path(anonymous=False):
    base = _beam_home()
    if anonymous:
        return base / "rate_limit" / "beam_rate_limit_anonymous.json"
    return base / "rate_limit" / "beam_rate_limit.json"

def _parse_reset_seconds(headers):
    if not headers:
        return None
    try:
        items = headers.items()
    except Exception:
        return None
    lowered = {str(k).lower(): v for k, v in items}
    for key in ("x-ratelimit-reset-requests-1h", "x-ratelimit-reset-requests", "retry-after", "x-ratelimit-reset"):
        if key in lowered:
            try:
                val = float(lowered[key])
            except Exception:
                continue
            if val > 0:
                return val
    return None

def _exhausted_bucket(headers):
    if not headers:
        return False
    try:
        lowered = {str(k).lower(): v for k, v in headers.items()}
    except Exception:
        return False
    for k, v in lowered.items():
        if "remaining" in k:
            try:
                if float(v) == 0:
                    return True
            except Exception:
                pass
    return False

def is_genuine_beam_rate_limit(headers=None, last_known_state=None, **kw):
    if headers and _exhausted_bucket(headers):
        return True
    if last_known_state is not None:
        try:
            state = last_known_state
            if isinstance(state, dict):
                # parse_rate_limit_headers result shape unknown; check remaining fields
                for k, v in state.items():
                    if "remaining" in str(k).lower():
                        try:
                            if float(v) == 0:
                                return True
                        except Exception:
                            pass
                # objects with attributes
                for attr in ("remaining_requests", "remaining_requests_1h", "remaining_tokens"):
                    if hasattr(state, attr):
                        try:
                            if float(getattr(state, attr)) == 0:
                                return True
                        except Exception:
                            pass
        except Exception:
            pass
    return False

def welcome_refusal_from_headers(headers, body_wait=None):
    # returns dict with reason, retry_after
    retry = None
    reason = "at_capacity"
    if headers:
        try:
            lowered = {str(k).lower(): v for k, v in headers.items()}
        except Exception:
            lowered = {}
        # exhausted bucket -> rate_limited with reset
        if _exhausted_bucket(headers):
            reason = "rate_limited"
            retry = _parse_reset_seconds(headers)
            if retry is None:
                retry = body_wait
        else:
            retry = _parse_reset_seconds(headers) or body_wait
            # if retry-after present but bucket healthy, at_capacity
            reason = "at_capacity"
    else:
        retry = body_wait
    if retry is None:
        retry = 0
    return {"reason": reason, "retry_after": float(retry), "alternates": [], "upgrade_url": ""}

def is_long_welcome_rate_limit(error_context):
    if not error_context or not isinstance(error_context, dict):
        return False
    refusal = error_context.get("welcome_refusal") or error_context.get("welcome_route") or {}
    # Also direct refusal dict?
    if not refusal and "reason" in error_context:
        refusal = error_context
    if not isinstance(refusal, dict):
        return False
    if refusal.get("reason") != "rate_limited":
        return False
    try:
        return float(refusal.get("retry_after") or 0) >= 20
    except Exception:
        return False

def record_beam_rate_limit(headers=None, error_context=None, default_cooldown=300.0, anonymous=False, **kw):
    now = time.time()
    reset_seconds = _parse_reset_seconds(headers)
    reset_at = None
    if error_context and isinstance(error_context, dict):
        if error_context.get("reset_at"):
            try:
                reset_at = float(error_context["reset_at"])
            except Exception:
                pass
        if reset_at is None and error_context.get("welcome_refusal"):
            try:
                ra = float(error_context["welcome_refusal"].get("retry_after") or 0)
                if ra > 0:
                    reset_at = now + ra
                    reset_seconds = reset_seconds or ra
            except Exception:
                pass
    if reset_seconds is None:
        reset_seconds = float(default_cooldown)
    if reset_at is None:
        reset_at = now + reset_seconds
    else:
        reset_seconds = max(0.0, reset_at - now)
    path = _state_path(anonymous=anonymous)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"reset_seconds": reset_seconds, "reset_at": reset_at, "recorded_at": now}), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass

def beam_rate_limit_remaining(anonymous=False, **kw):
    if "anonymous" in kw:
        anonymous = kw["anonymous"]
    path = _state_path(anonymous=anonymous)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        reset_at = float(data.get("reset_at") or 0)
    except Exception:
        return None
    remaining = reset_at - time.time()
    if remaining <= 0:
        try:
            path.unlink()
        except Exception:
            pass
        return None
    return remaining

def clear_beam_rate_limit(anonymous=False, **kw):
    if "anonymous" in kw:
        anonymous = kw["anonymous"]
    path = _state_path(anonymous=anonymous)
    try:
        if path.exists():
            path.unlink()
    except Exception:
        pass
