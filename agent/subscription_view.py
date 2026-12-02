"""Surface-agnostic subscription view."""
from __future__ import annotations
import os
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Optional

def _dec(v):
    if v is None:
        return None
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None

@dataclass
class SubscriptionTier:
    tier_id: str
    name: str = ""
    tier_order: int = 0
    dollars_per_month: Optional[Decimal] = None
    monthly_credits: Optional[Decimal] = None
    is_current: bool = False
    is_enabled: bool = True

@dataclass
class CurrentSubscription:
    tier_id: str = ""
    tier_name: str = ""
    monthly_credits: Optional[Decimal] = None
    credits_remaining: Optional[Decimal] = None
    cycle_ends_at: Optional[str] = None
    cancel_at_period_end: bool = False
    cancellation_effective_at: Optional[str] = None

@dataclass
class SubscriptionState:
    logged_in: bool = False
    org_name: Optional[str] = None
    org_id: Optional[str] = None
    role: Optional[str] = None
    context: Optional[str] = None
    current: Optional[CurrentSubscription] = None
    tiers: tuple = ()
    portal_url: Optional[str] = None
    can_change_plan_raw: Optional[bool] = None
    @property
    def is_admin(self):
        return (self.role or "").upper() in ("OWNER", "ADMIN")
    @property
    def can_change_plan(self):
        if self.can_change_plan_raw is not None:
            return bool(self.can_change_plan_raw)
        return self.is_admin

@dataclass
class SubscriptionChangePreview:
    effect: str = ""
    reason: Optional[str] = None
    current_tier_id: str = ""
    current_tier_name: str = ""
    target_tier_id: str = ""
    target_tier_name: str = ""
    monthly_credits_delta: Optional[Decimal] = None
    amount_due_now_cents: int = 0
    effective_at: Optional[str] = None

def subscription_manage_url(state, plan=None):
    if not state or not state.portal_url:
        return None
    base = state.portal_url.rstrip("/")
    # strip /billing suffix if present? tests: portal_url="https://portal.example/billing" -> .../manage-subscription?org_id=org_1&plan=plus
    # and "https://p.example.com/" -> "https://p.example.com/manage-subscription"
    # So replace trailing /billing with /manage-subscription
    if base.endswith("/billing"):
        base = base[: -len("/billing")]
    params = []
    if getattr(state, "org_id", None):
        params.append(f"org_id={state.org_id}")
    if plan:
        params.append(f"plan={plan}")
    url = f"{base}/manage-subscription"
    if params:
        url += "?" + "&".join(params)
    return url

def format_tier_row(tier):
    name = tier.name or (tier.tier_id.title() if tier.tier_id else "")
    parts = [name]
    if tier.dollars_per_month is not None:
        d = tier.dollars_per_month
        ds = format(d.normalize(), 'f') if d == d.to_integral() else format(d, 'f')
        parts.append(f"${ds}/mo")
    if tier.monthly_credits not in (None, Decimal(0)):
        mc = tier.monthly_credits
        mcs = format(mc.normalize(), 'f') if mc == mc.to_integral() else format(mc, 'f')
        parts.append(f"${mcs} credits/mo")
    return " · ".join(parts)

def selectable_tiers(state):
    if not state or not state.tiers:
        return ()
    return tuple(t for t in state.tiers if t.is_enabled and t.tier_order > 0)

def is_upgrade(state, tier_id):
    if not state or not state.current:
        return False
    cur_order = None
    tgt_order = None
    for t in state.tiers:
        if t.tier_id == state.current.tier_id:
            cur_order = t.tier_order
        if t.tier_id == tier_id:
            tgt_order = t.tier_order
    if cur_order is None or tgt_order is None:
        return False
    return tgt_order > cur_order

def subscription_state_from_payload(payload, portal_url=None):
    if not isinstance(payload, dict):
        return SubscriptionState(logged_in=False, portal_url=portal_url)
    org = payload.get("org") or {}
    current_raw = payload.get("current") or None
    current = None
    if isinstance(current_raw, dict) and current_raw:
        current = CurrentSubscription(
            tier_id=current_raw.get("tierId") or current_raw.get("tier_id") or "",
            tier_name=current_raw.get("tierName") or current_raw.get("tier_name") or "",
            monthly_credits=_dec(current_raw.get("monthlyCredits")),
            credits_remaining=_dec(current_raw.get("creditsRemaining")),
            cycle_ends_at=current_raw.get("cycleEndsAt"),
            cancel_at_period_end=bool(current_raw.get("cancelAtPeriodEnd") or False),
            cancellation_effective_at=current_raw.get("cancellationEffectiveAt"),
        )
    tiers = []
    for tr in payload.get("tiers") or []:
        if not isinstance(tr, dict):
            continue
        tiers.append(SubscriptionTier(
            tier_id=tr.get("tierId") or tr.get("tier_id") or "",
            name=tr.get("name") or "",
            tier_order=int(tr.get("tierOrder") or 0),
            dollars_per_month=_dec(tr.get("dollarsPerMonthDisplay") if tr.get("dollarsPerMonthDisplay") is not None else tr.get("dollarsPerMonth")),
            monthly_credits=_dec(tr.get("monthlyCredits")),
            is_current=bool(tr.get("isCurrent")),
            is_enabled=bool(tr.get("isEnabled", True)),
        ))
    return SubscriptionState(
        logged_in=True,
        org_name=org.get("name"),
        org_id=org.get("id"),
        role=org.get("role"),
        context=payload.get("context"),
        current=current,
        tiers=tuple(tiers),
        portal_url=portal_url,
        can_change_plan_raw=payload.get("canChangePlan"),
    )

def subscription_change_preview_from_payload(payload):
    if not isinstance(payload, dict):
        return SubscriptionChangePreview()
    return SubscriptionChangePreview(
        effect=payload.get("effect") or "",
        reason=payload.get("reason"),
        current_tier_id=payload.get("currentTierId") or "",
        current_tier_name=payload.get("currentTierName") or "",
        target_tier_id=payload.get("targetTierId") or "",
        target_tier_name=payload.get("targetTierName") or "",
        monthly_credits_delta=_dec(payload.get("monthlyCreditsDelta")),
        amount_due_now_cents=int(payload.get("amountDueNowCents") or 0),
        effective_at=payload.get("effectiveAt"),
    )

_DEV_FIXTURE_PORTAL = "https://portal.beam.ai/billing"

def dev_fixture_subscription_state():
    name = os.environ.get("BEAM_DEV_SUBSCRIPTION_FIXTURE")
    if not name:
        return None
    tiers = (
        SubscriptionTier(tier_id="free", name="Free", tier_order=0, dollars_per_month=Decimal(0), monthly_credits=Decimal(0), is_current=False, is_enabled=True),
        SubscriptionTier(tier_id="plus", name="Plus", tier_order=1, dollars_per_month=Decimal(20), monthly_credits=Decimal(22), is_current=True, is_enabled=True),
        SubscriptionTier(tier_id="ultra", name="Ultra", tier_order=3, dollars_per_month=Decimal(200), monthly_credits=Decimal(220), is_current=False, is_enabled=True),
    )
    return SubscriptionState(
        logged_in=True, org_name="Acme", org_id="org_acme", role="OWNER", context="personal",
        current=CurrentSubscription(tier_id="plus", tier_name="Plus", monthly_credits=Decimal(22)),
        tiers=tiers, portal_url=_DEV_FIXTURE_PORTAL,
    )

def build_subscription_state(*a, **kw):
    fixture = dev_fixture_subscription_state()
    if fixture is not None:
        return fixture
    # fail-open offline state
    return SubscriptionState(logged_in=False, portal_url=_DEV_FIXTURE_PORTAL)
