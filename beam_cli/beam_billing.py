"""Beam billing — local stub (no remote Portal).

Remote Portal billing was removed: Beam is local-first and operates without
external proprietary gateways, Portal auth, or hosted billing. The exception hierarchy is
preserved so existing callers (``tui_gateway/methods_session.py``) keep the
typed contract without any network call.
"""
from __future__ import annotations
import os
from typing import Optional

_REMOVED = "Beam portal billing removed — use independent provider billing in config"
DEFAULT_PORTAL_BASE_URL = "https://portal.beam.eco"


def resolve_portal_base_url(override: Optional[str] = None) -> str:
    if override:
        return override
    return os.environ.get("BEAM_PORTAL_BASE_URL") or DEFAULT_PORTAL_BASE_URL


class BillingError(Exception):
    def __init__(self, message="", status=None, portal_url=None, **kw):
        super().__init__(message)
        self.status = status
        self.portal_url = None
        for k, v in kw.items():
            setattr(self, k, v)


class BillingAuthError(BillingError):
    pass


class BillingSessionRevoked(BillingAuthError):
    pass


class BillingRateLimited(BillingError):
    def __init__(self, message="", retry_after=None, **kw):
        super().__init__(message, **kw)
        self.retry_after = retry_after


class BillingTransient(BillingError):
    def __init__(self, message="", status=None, retry_after=None, error=None, **kw):
        super().__init__(message, status=status, **kw)
        self.retry_after = retry_after
        self.error = error


class BillingStripeUnavailable(BillingTransient):
    pass


class BillingUpgradeCapExceeded(BillingTransient):
    pass


class BillingScopeRequired(BillingError):
    pass


class BillingRemoteSpendingRevoked(BillingError):
    def __init__(self, message="", actor=None, recovery=None, **kw):
        super().__init__(message, **kw)
        self.actor = actor
        self.recovery = recovery


def _raise_for_billing_status(status: int, body: dict | None = None, headers=None) -> None:
    body = body or {}
    err = body.get("error") or ""
    msg = body.get("message") or err
    retry_after = None
    if headers:
        ra = headers.get("Retry-After") or headers.get("retry-after")
        if ra:
            try:
                retry_after = int(ra)
            except (ValueError, TypeError):
                pass
    if status == 401:
        raise BillingAuthError(msg, status=401, error=err)
    if status == 403 and err == "insufficient_scope":
        p_url = body.get("portalUrl") or ""
        if p_url and not p_url.startswith("http"):
            p_url = resolve_portal_base_url().rstrip("/") + "/" + p_url.lstrip("/")
        exc = BillingScopeRequired(msg, status=403, error=err)
        exc.portal_url = p_url
        raise exc
    if status == 503 and err == "stripe_unavailable":
        raise BillingStripeUnavailable(msg, status=status, retry_after=retry_after, error=err)
    if status == 429 and err == "upgrade_cap_exceeded":
        raise BillingUpgradeCapExceeded(msg, status=status, retry_after=retry_after, error=err)
    if status in (429, 503):
        raise BillingTransient(f"Billing transient error: {msg}", status=status, retry_after=retry_after, error=err)
    raise BillingError(f"Billing error: {msg}", status=status, error=err)


_raise_for_error = _raise_for_billing_status


def _raise_local() -> None:
    raise BillingError(_REMOVED)


def get_billing_state():
    _raise_local()


def get_charge_status(charge_id):
    _raise_local()


def post_subscription_preview(*a, **kw):
    _raise_local()


def put_subscription_pending_change(*a, **kw):
    _raise_local()


def post_subscription_upgrade(*a, **kw):
    _raise_local()


def post_subscription_change(*a, **kw):
    _raise_local()
