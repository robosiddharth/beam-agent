"""Normalized Beam Portal account entitlement helpers (stub, fail-open)."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Optional

FREE_TIER_NEEDS_ACCOUNT = "Managed cloud accounts are disabled in local-first Beam."
FREE_TIER_NEEDS_ACCOUNT_CHAT = FREE_TIER_NEEDS_ACCOUNT

@dataclass
class NousPortalSubscriptionInfo:
    plan: Optional[str] = None
    tier: Any = None
    monthly_charge: Optional[float] = None
    monthly_credits: Optional[float] = None
    credits_remaining: float = 0.0
    rollover_credits: float = 0.0
    current_period_end: Optional[str] = None

@dataclass
class NousPaidServiceAccessInfo:
    allowed: bool = False
    paid_access: bool = False
    reason: str = ""
    organisation_id: Optional[str] = None
    subscription_credits_remaining: float = 0.0
    purchased_credits_remaining: float = 0.0
    total_usable_credits: float = 0.0
    member_spend_cap_exceeded: Optional[bool] = None
    member_spend_cap_usd: Any = None
    member_spend_usd: Any = None
    member_spend_cap_remaining_usd: Any = None

@dataclass
class NousToolAccessInfo:
    allowed: bool = False

@dataclass
class NousPortalAccountInfo:
    logged_in: bool = False
    source: str = "none"
    fresh: bool = False
    email: Optional[str] = None
    privy_did: Optional[str] = None
    org_id: Optional[str] = None
    org_slug: Optional[str] = None
    org_name: Optional[str] = None
    portal_base_url: Optional[str] = None
    paid_service_access: Optional[bool] = None
    paid_service_access_info: Optional[NousPaidServiceAccessInfo] = None
    subscription: Optional[NousPortalSubscriptionInfo] = None
    purchased_credits_remaining: float = 0.0
    inference_credential_present: bool = False
    credential_source: Optional[str] = None
    is_anonymous_tier: bool = False
    error: Optional[Exception] = None
    @property
    def is_paid(self):
        return bool(self.paid_service_access)
    @property
    def is_free_tier(self):
        return not bool(self.paid_service_access)

# Aliases for sovereign Beam naming
BeamAccountInfo = NousPortalAccountInfo
BeamPaidServiceAccessInfo = NousPaidServiceAccessInfo
BeamServiceAccessInfo = NousPaidServiceAccessInfo
BeamSubscriptionInfo = NousPortalSubscriptionInfo
BeamToolAccessInfo = NousToolAccessInfo

def _subscription_from_payload(payload):
    if not isinstance(payload, dict):
        return None
    def _f(v):
        try:
            f = float(v)
            return f if f == f else 0.0
        except Exception:
            return 0.0
    return NousPortalSubscriptionInfo(
        plan=payload.get("plan"),
        tier=payload.get("tier"),
        monthly_charge=payload.get("monthly_charge"),
        monthly_credits=_f(payload.get("monthly_credits")) if payload.get("monthly_credits") is not None else None,
        credits_remaining=_f(payload.get("credits_remaining")),
        rollover_credits=_f(payload.get("rollover_credits")),
        current_period_end=payload.get("current_period_end"),
    )

def _fetch_beam_account_info(*a, **kw):
    return None

def _info_from_valid_jwt(token, *a, **kw):
    return NousPortalAccountInfo(logged_in=True, source="jwt")

_cache = {}
def reset_beam_portal_account_info_cache():
    _cache.clear()

def get_beam_portal_account_info(force_fresh=False, **kw):
    # Try auth store JWT (offline, no network)
    try:
        from beam_cli.auth import get_provider_auth_state
        state = get_provider_auth_state("beam") or {}
    except Exception:
        state = {}
    token = state.get("access_token") if isinstance(state, dict) else None
    pool_entry_label = None
    if not token:
        # check credential pool for OAuth entry or inference key
        try:
            from agent.credential_pool import load_pool
            pool = load_pool("beam")
            if pool and pool.has_credentials():
                entries = pool.entries() if hasattr(pool, "entries") else []
                if entries:
                    e = entries[0]
                    pool_entry_label = getattr(e, "label", None)
                    token = getattr(e, "access_token", None)
                    if not token:
                        return NousPortalAccountInfo(
                            logged_in=False,
                            source="inference_key",
                            inference_credential_present=True,
                            credential_source=f"pool:{pool_entry_label}" if pool_entry_label else "pool",
                            paid_service_access=None
                        )
        except Exception:
            pass
        if not token:
            return NousPortalAccountInfo(logged_in=False, source="none")
    # has token: try fetch, else JWT-derived
    try:
        payload = _fetch_beam_account_info()
    except Exception as e:
        payload = None
        err = e
    else:
        err = None
    if isinstance(payload, dict):
        psa_raw = payload.get("paid_service_access") or {}
        psa = NousPaidServiceAccessInfo(
            allowed=bool(psa_raw.get("allowed")),
            paid_access=bool(psa_raw.get("paid_access")),
            reason=psa_raw.get("reason") or "",
            organisation_id=psa_raw.get("organisation_id"),
            subscription_credits_remaining=float(psa_raw.get("subscription_credits_remaining") or 0),
            purchased_credits_remaining=float(psa_raw.get("purchased_credits_remaining") or payload.get("purchased_credits_remaining") or 0),
            total_usable_credits=float(psa_raw.get("total_usable_credits") or 0),
            member_spend_cap_exceeded=psa_raw.get("member_spend_cap_exceeded"),
            member_spend_cap_usd=float(psa_raw["member_spend_cap_usd"]) if psa_raw.get("member_spend_cap_usd") is not None else None,
            member_spend_usd=float(psa_raw["member_spend_usd"]) if psa_raw.get("member_spend_usd") is not None else None,
            member_spend_cap_remaining_usd=float(psa_raw["member_spend_cap_remaining_usd"]) if psa_raw.get("member_spend_cap_remaining_usd") is not None else None,
        )
        user = payload.get("user") or {}
        org = payload.get("organisation") or {}
        return NousPortalAccountInfo(
            logged_in=True, source="account_api", fresh=bool(force_fresh),
            email=user.get("email"), privy_did=user.get("privy_did"), org_id=org.get("id") or psa.organisation_id,
            paid_service_access=psa.allowed, paid_service_access_info=psa,
            subscription=_subscription_from_payload(payload.get("subscription")),
            purchased_credits_remaining=psa.purchased_credits_remaining,
            credential_source=f"pool:{pool_entry_label}" if pool_entry_label else None,
            portal_base_url=state.get("portal_base_url") if isinstance(state, dict) else None,
        )
    # JWT-derived fallback: check anonymous tier claim
    is_anon = False
    paid = False
    try:
        import base64, json
        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        claims = json.loads(base64.urlsafe_b64decode(part))
        tier = str(claims.get("account_tier") or "").strip().lower()
        is_anon = tier == "anonymous"
        paid = bool(claims.get("paid_access")) and not is_anon
    except Exception:
        pass
    return NousPortalAccountInfo(logged_in=True, source="jwt", fresh=False, paid_service_access=paid, is_anonymous_tier=is_anon, error=err, portal_base_url=state.get("portal_base_url") if isinstance(state, dict) else None)

def beam_portal_topup_url(portal_base_url=None, org_slug=None, org_id=None):
    base = (portal_base_url or "").rstrip("/")
    if org_slug:
        return f"{base}/orgs/{org_slug}/billing?topup=open"
    return f"{base}/billing?topup=open"

def beam_policy_present(info=None):
    try:
        from beam_cli import auth as auth_mod
        state = auth_mod.get_provider_auth_state("beam")
    except Exception:
        return None
    if not isinstance(state, dict):
        return None
    token = state.get("access_token")
    if not isinstance(token, str) or token.count(".") < 2:
        return None
    try:
        import base64
        import json

        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        claims = json.loads(base64.urlsafe_b64decode(part))
    except Exception:
        return None
    if not isinstance(claims, dict):
        return None
    val = claims.get("policy_present")
    return val if isinstance(val, bool) else None


def beam_policy_notice(removed: bool = True) -> str:
    if not removed or beam_policy_present() is not True:
        return ""
    return "Model list filtered by your organisation's policy."

def format_beam_portal_entitlement_message(info, capability="", in_chat=False):
    if info is None:
        return None
    if getattr(info, "is_anonymous_tier", False):
        return FREE_TIER_NEEDS_ACCOUNT
    psa = getattr(info, "paid_service_access_info", None)
    if psa and getattr(psa, "member_spend_cap_exceeded", None):
        cap = psa.member_spend_cap_usd
        spend = psa.member_spend_usd
        credits_avail = psa.purchased_credits_remaining
        parts = ["Your member spend cap"]
        if cap is not None and spend is not None:
            parts.append(f"(${float(cap):.2f}) has been exceeded (current spend: ${float(spend):.2f}).")
        elif cap is not None:
            parts.append(f"(${float(cap):.2f}) has been exceeded.")
        else:
            parts.append("has been exceeded.")
        if credits_avail:
            parts.append(f"Available credits: ${float(credits_avail):.2f}.")
        parts.append("Contact your organisation admin.")
        return " ".join(parts)
    if info.paid_service_access:
        return None
    if info.logged_in:
        return FREE_TIER_NEEDS_ACCOUNT
    return None
