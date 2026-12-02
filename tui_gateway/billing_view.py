"""Billing serializers — sovereign local mode.

No proprietary billing, no portal round-trips. Every serializer returns a
clean local dummy so frontend consumers never crash or poll dead servers.
Marketplace / skills / MCP / BYOK provider code is untouched.
"""
from __future__ import annotations
from typing import Optional
from .method_ctx import bind_module

LOCAL = {"ok": True, "billing_enabled": False, "local_mode": True}

def _wire_str(value):
    return None if value is None else str(value)

def _serialize_billing_error(exc):
    if exc is None:
        return {"ok": True, "billing_enabled": False, "local_mode": True, "error": None, "message": "Local mode — billing disabled.", "portal_url": None, "retry_after": None, "payload": {}}
    from beam_cli.beam_billing import BillingRateLimited
    err = getattr(exc, "error", None)
    if not err and isinstance(exc, BillingRateLimited):
        err = "rate_limited"
    return {
        "ok": False,
        "billing_enabled": False,
        "local_mode": True,
        "status": getattr(exc, "status", None),
        "error": err,
        "message": str(exc),
        "portal_url": getattr(exc, "portal_url", None),
        "retry_after": getattr(exc, "retry_after", None),
        "payload": getattr(exc, "payload", {}) if isinstance(getattr(exc, "payload", None), dict) else {},
    }

def _serialize_card(card):
    if not card:
        return None
    return {
        "brand": card.brand,
        "last4": card.last4,
        "masked": card.masked,
        "display": card.display,
        "resolved_via": card.resolved_via,
    }

def _serialize_payment_method(pm):
    if not pm:
        return None
    d = {"kind": pm.kind}
    if getattr(pm, "brand", None) is not None:
        d["brand"] = pm.brand
    if getattr(pm, "last4", None) is not None:
        d["last4"] = pm.last4
    if getattr(pm, "wallet", None) is not None:
        d["wallet"] = pm.wallet
    if getattr(pm, "email", None) is not None:
        d["email"] = pm.email
    if getattr(pm, "resolved_via", None) is not None:
        d["resolved_via"] = pm.resolved_via
    return d

def _serialize_monthly_cap(mc):
    if not mc:
        return None
    return {
        "limit_usd": _wire_str(mc.limit_usd),
        "spent_this_month_usd": _wire_str(mc.spent_this_month_usd),
        "is_default_ceiling": mc.is_default_ceiling,
    }

def _serialize_auto_reload(ar, format_money=None):
    if not ar:
        return None
    card_dict = None
    if getattr(ar, "card", None):
        if ar.card.kind == "distinct":
            card_dict = {
                "kind": ar.card.kind,
                "payment_method_id": ar.card.payment_method_id,
                "brand": ar.card.brand,
                "last4": ar.card.last4,
            }
        else:
            card_dict = {"kind": ar.card.kind}
    return {
        "enabled": ar.enabled,
        "threshold_usd": _wire_str(ar.threshold_usd),
        "reload_to_usd": _wire_str(ar.reload_to_usd),
        "card": card_dict,
    }

def _serialize_billing_state(state=None, *, free_tier_account: bool = False) -> dict:
    if state is None:
        return {**LOCAL, "logged_in": False, "free_tier_account": False, "free_tier_model": None,
                "org_name": None, "org_slug": None, "role": None, "is_admin": False,
                "can_change_plan": False, "can_charge": False, "balance_usd": None,
                "balance_display": None, "cli_billing_enabled": False,
                "charge_presets": [], "charge_presets_display": [], "min_usd": None, "max_usd": None,
                "card": None, "payment_method": None, "monthly_cap": None, "auto_reload": None,
                "portal_url": None, "error": None, "usage": {"ok": True, "available": False}}

    from agent.billing_view import format_money
    balance = getattr(state, "balance_usd", None)
    presets = getattr(state, "charge_presets", ()) or ()
    return {
        **LOCAL,
        "ok": True,
        "logged_in": bool(getattr(state, "logged_in", False)),
        "free_tier_account": free_tier_account,
        "free_tier_model": None,
        "org_name": getattr(state, "org_name", None),
        "org_slug": getattr(state, "org_slug", None),
        "role": getattr(state, "role", None),
        "is_admin": getattr(state, "is_admin", False),
        "can_change_plan": getattr(state, "can_change_plan", False),
        "can_charge": getattr(state, "can_charge", False),
        "balance_usd": _wire_str(balance),
        "balance_display": format_money(balance) if balance is not None else None,
        "cli_billing_enabled": getattr(state, "cli_billing_enabled", False),
        "charge_presets": [_wire_str(p) for p in presets],
        "charge_presets_display": [format_money(p) for p in presets],
        "min_usd": _wire_str(getattr(state, "min_usd", None)),
        "max_usd": _wire_str(getattr(state, "max_usd", None)),
        "card": _serialize_card(getattr(state, "card", None)),
        "payment_method": _serialize_payment_method(getattr(state, "payment_method", None)),
        "monthly_cap": _serialize_monthly_cap(getattr(state, "monthly_cap", None)),
        "auto_reload": _serialize_auto_reload(getattr(state, "auto_reload", None)),
        "portal_url": getattr(state, "portal_url", None),
        "error": getattr(state, "error", None),
        "usage": {"ok": True, "available": False},
    }

def _usage_payload(state=None) -> dict:
    return {"ok": True, "available": False, "billing_enabled": False, "local_mode": True}

def _serialize_usage_bar(bar=None):
    return None

def _serialize_usage_model(model=None) -> dict:
    return {"ok": True, "available": False, "billing_enabled": False, "local_mode": True}

def _serialize_subscription_state(state=None) -> dict:
    return {**LOCAL, "logged_in": False, "is_admin": False, "can_change_plan": False,
            "org_name": None, "org_id": None, "role": None, "context": None,
            "current": None, "tiers": [], "portal_url": None, "error": None,
            "usage": {"ok": True, "available": False}}

def _serialize_subscription_preview(p=None) -> dict:
    if not p or not isinstance(p, dict):
        return {
            "ok": True,
            "effect": "no_op",
            "reason": None,
            "current_tier_id": None,
            "current_tier_name": None,
            "target_tier_id": None,
            "target_tier_name": None,
            "monthly_credits_delta": None,
            "amount_due_now_cents": 0,
            "effective_at": None,
        }
    return {
        "ok": True,
        "effect": p.get("effect") or "no_op",
        "reason": p.get("reason"),
        "current_tier_id": p.get("currentTierId") or p.get("current_tier_id"),
        "current_tier_name": p.get("currentTierName") or p.get("current_tier_name"),
        "target_tier_id": p.get("targetTierId") or p.get("target_tier_id"),
        "target_tier_name": p.get("targetTierName") or p.get("target_tier_name"),
        "monthly_credits_delta": p.get("monthlyCreditsDelta") or p.get("monthly_credits_delta"),
        "amount_due_now_cents": p.get("amountDueNowCents") if "amountDueNowCents" in p else p.get("amount_due_now_cents", 0),
        "effective_at": p.get("effectiveAt") or p.get("effective_at"),
    }

def register(server) -> None:
    bind_module(globals(), server, skip=("_",))
