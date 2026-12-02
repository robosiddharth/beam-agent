"""Credits header parsing, state tracking, and notice policy for Beam."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

CREDITS_NOTICE_KIND = "sticky"
CREDITS_RESTORED_TTL_MS = 6000
GRANT_UNSPENT_MIN_MICROS = 10_000

_USD_RE = re.compile(r"^-?\d+\.\d{2}$")
_seen_usage_bands: dict[str, Optional[int]] = {}


@dataclass
class AgentNotice:
    """A notice emitted to user interfaces / logging."""
    key: str = ""
    text: str = ""
    level: str = "info"  # "info", "warning", "error", "success"
    kind: str = "sticky"  # "sticky", "ttl"
    ttl_ms: Optional[int] = None
    id: Optional[str] = None


@dataclass
class CreditsState:
    """Snapshot of account credits state from inference headers or account service."""
    remaining_micros: int = 0
    remaining_usd: Optional[str] = None
    subscription_micros: int = 0
    subscription_usd: Optional[str] = None
    subscription_limit_micros: Optional[int] = None
    subscription_limit_usd: Optional[str] = None
    rollover_micros: int = 0
    purchased_micros: int = 0
    purchased_usd: Optional[str] = None
    tool_pool_micros: int = 0
    tool_pool_gated_off: bool = False
    denominator_kind: str = "none"
    paid_access: bool = True
    disabled_reason: Optional[str] = None
    as_of_ms: Optional[int] = None
    version: int = 1
    captured_at: Optional[float] = None
    from_header: bool = True

    @property
    def depleted(self) -> bool:
        return not self.paid_access

    @property
    def age_seconds(self) -> float:
        if self.captured_at is None:
            return float("inf")
        return max(0.0, time.time() - self.captured_at)

    @property
    def used_fraction(self) -> Optional[float]:
        if self.denominator_kind != "subscription_cap":
            return None
        if self.subscription_limit_micros is None or self.subscription_limit_micros <= 0:
            return None
        used = (self.subscription_limit_micros - self.subscription_micros) / self.subscription_limit_micros
        return min(1.0, max(0.0, used))


def new_credits_latch() -> dict:
    return {
        "active": set(),
        "seen_below_90": False,
        "usage_band": None,
        "seen_grant_unspent": False,
    }


def parse_credits_headers(headers: Mapping[str, Any]) -> Optional[CreditsState]:
    """Parse x-beam-credits-* response headers into CreditsState. Returns None on missing/invalid."""
    if not headers:
        return None

    # Lowercase headers map
    norm = {str(k).lower(): str(v) for k, v in headers.items()}

    # Must contain version or remaining micros to be relevant
    v_raw = norm.get("x-beam-credits-version")
    rem_micros_raw = norm.get("x-beam-credits-remaining-micros")
    if v_raw is None and rem_micros_raw is None:
        return None

    try:
        version = int(v_raw) if v_raw is not None else 1
    except (ValueError, TypeError):
        return None

    denom_kind = norm.get("x-beam-credits-denominator-kind", "none")
    if denom_kind not in ("subscription_cap", "none"):
        return None

    def _parse_usd(val: Optional[str]) -> Optional[str]:
        if val is None:
            return None
        if not _USD_RE.match(val):
            raise ValueError("invalid usd format")
        return val

    def _parse_int(val: Optional[str], allow_negative: bool = False) -> Optional[int]:
        if val is None:
            return None
        n = int(val)
        if n < 0 and not allow_negative:
            raise ValueError("negative int not allowed")
        return n

    try:
        # Remaining
        rem_micros = _parse_int(rem_micros_raw)
        if rem_micros is None:
            return None
        rem_usd = _parse_usd(norm.get("x-beam-credits-remaining-usd"))

        # Subscription
        sub_micros = _parse_int(norm.get("x-beam-credits-subscription-micros"), allow_negative=True) or 0
        sub_usd = _parse_usd(norm.get("x-beam-credits-subscription-usd"))

        # Subscription limit: both must be present or both absent
        lim_micros_raw = norm.get("x-beam-credits-subscription-limit-micros")
        lim_usd_raw = norm.get("x-beam-credits-subscription-limit-usd")

        if lim_micros_raw is not None and lim_usd_raw is not None:
            lim_micros = _parse_int(lim_micros_raw)
            lim_usd = _parse_usd(lim_usd_raw)
        else:
            lim_micros = None
            lim_usd = None

        # Rollover & purchased
        rollover_micros = _parse_int(norm.get("x-beam-credits-rollover-micros")) or 0
        purchased_micros = _parse_int(norm.get("x-beam-credits-purchased-micros")) or 0
        purchased_usd = _parse_usd(norm.get("x-beam-credits-purchased-usd"))

        # Tool pool
        tool_micros = _parse_int(norm.get("x-beam-tool-pool-micros")) or 0
        gated_off_raw = norm.get("x-beam-tool-pool-gated-off", "false").lower()
        tool_gated = (gated_off_raw == "true")

        # Paid access
        paid_access_raw = norm.get("x-beam-credits-paid-access", "true").lower()
        paid_access = (paid_access_raw == "true")

        # as_of_ms
        as_of_raw = norm.get("x-beam-credits-as-of-ms")
        as_of_ms = _parse_int(as_of_raw) if as_of_raw is not None else None

        disabled_reason = norm.get("x-beam-credits-disabled-reason")

        return CreditsState(
            remaining_micros=rem_micros,
            remaining_usd=rem_usd,
            subscription_micros=sub_micros,
            subscription_usd=sub_usd,
            subscription_limit_micros=lim_micros,
            subscription_limit_usd=lim_usd,
            rollover_micros=rollover_micros,
            purchased_micros=purchased_micros,
            purchased_usd=purchased_usd,
            tool_pool_micros=tool_micros,
            tool_pool_gated_off=tool_gated,
            denominator_kind=denom_kind,
            paid_access=paid_access,
            disabled_reason=disabled_reason,
            as_of_ms=as_of_ms,
            version=version,
            captured_at=time.time(),
            from_header=True,
        )
    except Exception:
        return None


def dev_fixture_credits_state() -> Optional[CreditsState]:
    """Parse BEAM_DEV_CREDITS_FIXTURE named preset or JSON environment variable if set."""
    val = os.environ.get("BEAM_DEV_CREDITS_FIXTURE")
    if not val:
        return None
    now = time.time()
    if val == "healthy":
        return CreditsState(
            remaining_micros=30_340_000,
            remaining_usd="30.34",
            subscription_micros=18_000_000,
            subscription_usd="18.00",
            subscription_limit_micros=20_000_000,
            subscription_limit_usd="20.00",
            denominator_kind="subscription_cap",
            paid_access=True,
            captured_at=now,
            from_header=False,
        )
    if val == "sub_90pct":
        return CreditsState(
            remaining_micros=2_000_000,
            remaining_usd="2.00",
            subscription_micros=2_000_000,
            subscription_usd="2.00",
            subscription_limit_micros=20_000_000,
            subscription_limit_usd="20.00",
            denominator_kind="subscription_cap",
            paid_access=True,
            captured_at=now,
            from_header=False,
        )
    if val == "depleted":
        return CreditsState(
            remaining_micros=0,
            remaining_usd="0.00",
            subscription_micros=0,
            subscription_usd="0.00",
            denominator_kind="none",
            paid_access=False,
            disabled_reason="out_of_credits",
            captured_at=now,
            from_header=False,
        )
    try:
        data = json.loads(val)
        return CreditsState(
            remaining_micros=int(data.get("remaining_micros", 0)),
            remaining_usd=data.get("remaining_usd"),
            subscription_micros=int(data.get("subscription_micros", 0)),
            subscription_usd=data.get("subscription_usd"),
            subscription_limit_micros=data.get("subscription_limit_micros"),
            subscription_limit_usd=data.get("subscription_limit_usd"),
            rollover_micros=int(data.get("rollover_micros", 0)),
            purchased_micros=int(data.get("purchased_micros", 0)),
            purchased_usd=data.get("purchased_usd"),
            tool_pool_micros=int(data.get("tool_pool_micros", 0)),
            tool_pool_gated_off=bool(data.get("tool_pool_gated_off", False)),
            denominator_kind=data.get("denominator_kind", "none"),
            paid_access=bool(data.get("paid_access", True)),
            disabled_reason=data.get("disabled_reason"),
            captured_at=now,
            from_header=False,
        )
    except Exception:
        return None


def is_free_tier_model(model: str, base_url: str) -> bool:
    """Check if model is on free tier without network calls."""
    try:
        if not model:
            return False
        if model.startswith("stealth/") or ":free" in model:
            return True

        norm_base = (base_url or "").strip().rstrip("/")
        if "welcome" in norm_base:
            return True
        if not norm_base:
            return False

        from beam_cli import models_pricing
        cache = getattr(models_pricing, "_pricing_cache", None)
        if cache and isinstance(cache, dict):
            for k in (norm_base, norm_base.removesuffix("/v1")):
                for ckey, entry in cache.items():
                    if (ckey == k or ckey.startswith(k)) and isinstance(entry, dict) and model in entry:
                        m_info = entry[model]
                        if isinstance(m_info, dict):
                            if m_info.get("billing_mode") == "subscription":
                                return True
                            prompt_p = str(m_info.get("prompt", "0"))
                            comp_p = str(m_info.get("completion", "0"))
                            if prompt_p in ("0", "0.0") and comp_p in ("0", "0.0"):
                                return True
                            return False
        return False
    except Exception:
        return False


def _remember_shown_band(session_id: Optional[str], band: Optional[int]) -> None:
    """Remember the band last shown for a session to prevent re-announcing on rebuild."""
    if session_id:
        _seen_usage_bands[session_id] = band


def _warm_beam_pricing_cache() -> None:
    """Warm the Beam pricing cache."""
    try:
        from beam_cli import models_pricing
        models_pricing.get_pricing_for_provider("beam")
    except Exception:
        pass


def rewarm_pricing_before_depleted_notice(agent: Any) -> bool:
    """If catalog is cold or expired for a depleted notice, start background rewarm."""
    try:
        from beam_cli import models_pricing
        base_url = getattr(agent, "base_url", "") or ""
        norm_base = base_url.strip().rstrip("/")
        if not norm_base:
            return False

        cache = getattr(models_pricing, "_pricing_cache", {})
        retry = getattr(models_pricing, "_pricing_cache_retry_after", {})
        key = norm_base.removesuffix("/v1")
        now = time.monotonic()

        prefix = getattr(models_pricing, "_PRICING_AUTH_KEY_PREFIX", ":auth:")
        matched = [k for k in cache if k == key or k.startswith(key + prefix) or k.startswith(key)]
        is_expired = not matched or any(now > retry.get(k, 0) for k in matched if k in retry)

        if is_expired:
            if getattr(agent, "_credits_pricing_warm", None) and agent._credits_pricing_warm.is_alive():
                return True
            def _worker():
                try:
                    _warm_beam_pricing_cache()
                except Exception:
                    pass
                if hasattr(agent, "_emit_credits_notices"):
                    agent._emit_credits_notices()

            t = threading.Thread(target=_worker, name="pricing-warm", daemon=True)
            agent._credits_pricing_warm = t
            t.start()
            return True
        return False
    except Exception:
        return False


def _hydrate_seed_state(agent: Any, state: CreditsState) -> bool:
    """Hydrate seed credits state into agent."""
    if getattr(agent, "_credits_state", None) is not None:
        return False
    agent._credits_state = state
    if getattr(agent, "_credits_session_start_micros", None) is None:
        agent._credits_session_start_micros = state.remaining_micros

    latch = getattr(agent, "_credits_latch", None)
    if latch is None:
        latch = agent._credits_latch = new_credits_latch()

    session_id = getattr(agent, "session_id", None)
    if state.used_fraction is not None:
        latch["seen_below_90"] = True
        if session_id and session_id in _seen_usage_bands and _seen_usage_bands[session_id] is not None:
            latch["usage_band"] = _seen_usage_bands[session_id]
            latch["active"].add("credits.usage")

    if state.used_fraction is not None and state.used_fraction < 1.0 and state.subscription_micros >= GRANT_UNSPENT_MIN_MICROS:
        latch["seen_grant_unspent"] = True

    if hasattr(agent, "_emit_credits_notices"):
        agent._emit_credits_notices()
    return True


def seed_credits_at_session_start(agent: Any) -> bool:
    """Hydrate account credits at session start."""
    if getattr(agent, "provider", None) != "beam":
        return False
    if getattr(agent, "_credits_state", None) is not None:
        return False

    dev_flag = os.environ.get("BEAM_DEV_CREDITS")
    if dev_flag:
        fx = dev_fixture_credits_state()
        if fx is not None:
            return _hydrate_seed_state(agent, fx)

    # Background seed
    def _bg_seed():
        try:
            _warm_beam_pricing_cache()
        except Exception:
            pass
        try:
            from beam_cli import beam_account
            acc = beam_account.get_beam_portal_account_info()
            if acc is not None:
                info = getattr(acc, "paid_service_access_info", None)
                rem_usd = getattr(info, "total_usable_credits", 0.0) if info else 0.0
                rem_micros = int(round(rem_usd * 1_000_000))
                paid_access = bool(getattr(acc, "paid_service_access", False))
                state = CreditsState(
                    remaining_micros=rem_micros,
                    remaining_usd=f"{rem_usd:.2f}",
                    paid_access=paid_access,
                    captured_at=time.time(),
                    from_header=False,
                )
                if getattr(agent, "_credits_state", None) is None:
                    _hydrate_seed_state(agent, state)
                else:
                    if hasattr(agent, "_emit_credits_notices"):
                        agent._emit_credits_notices()
        except Exception:
            pass

    try:
        from agent import memory_provider
        thread = memory_provider.spawn_context_thread(target=_bg_seed, name="credits-seed", daemon=True)
        thread.start()
        return True
    except Exception:
        return False


def evaluate_credits_notices(
    state: CreditsState,
    latch: dict,
    *,
    model_is_free: bool = False,
) -> Tuple[list[AgentNotice], list[str]]:
    """Evaluate pure threshold notice policy against CreditsState and latch."""
    to_show: list[AgentNotice] = []
    to_clear: list[str] = []

    active = latch.setdefault("active", set())
    uf = state.used_fraction

    # 1. Update latch observation gates
    if uf is not None:
        if uf < 0.50:
            latch["seen_below_90"] = True
        if uf < 1.0 and state.subscription_micros >= GRANT_UNSPENT_MIN_MICROS:
            latch["seen_grant_unspent"] = True

    # 2. Usage band evaluation (50 -> 75 -> 90)
    current_band = latch.get("usage_band")
    target_band = None
    is_band_change = False

    # Top-up suppresses usage gauge
    if state.purchased_micros > 0:
        if "credits.usage" in active:
            to_clear.append("credits.usage")
            active.discard("credits.usage")
        latch["usage_band"] = None
    elif uf is not None and latch.get("seen_below_90"):
        if uf >= 0.90:
            target_band = 90
        elif uf >= 0.75:
            target_band = 75
        elif uf >= 0.50:
            target_band = 50

        if target_band is not None:
            if current_band != target_band:
                if "credits.usage" in active:
                    # Changing bands: clear previous band notice
                    to_clear.append("credits.usage")
                    is_band_change = True
                # Calculate used money
                lim_usd_f = float(state.subscription_limit_usd or "0")
                used_usd = lim_usd_f * uf
                level = "info" if target_band == 50 else "warning"
                text = (
                    f"Used ${used_usd:.2f} of ${state.subscription_limit_usd or '0.00'} monthly allowance ({target_band}% band)"
                )
                to_show.append(AgentNotice(
                    key="credits.usage",
                    text=text,
                    level=level,
                    kind=CREDITS_NOTICE_KIND,
                ))
                active.add("credits.usage")
                latch["usage_band"] = target_band
        else:
            # Below 50%
            if "credits.usage" in active:
                to_clear.append("credits.usage")
                active.discard("credits.usage")
            latch["usage_band"] = None
    else:
        # uf is None
        if "credits.usage" in active:
            to_clear.append("credits.usage")
            active.discard("credits.usage")
        latch["usage_band"] = None

    # 3. Grant spent notice
    if (
        state.denominator_kind == "subscription_cap"
        and uf is not None
        and uf >= 1.0
        and state.purchased_micros > 0
        and latch.get("seen_grant_unspent")
    ):
        if "credits.grant_spent" not in active:
            text = f"Monthly allowance exhausted. Now drawing from ${state.purchased_usd or '0.00'} purchased credits."
            to_show.append(AgentNotice(
                key="credits.grant_spent",
                text=text,
                level="warning",
                kind=CREDITS_NOTICE_KIND,
            ))
            active.add("credits.grant_spent")

    # 4. Depleted notice & recovery
    if state.depleted:
        if model_is_free:
            # Model is free: if depleted notice was active, clear it (no "restored")!
            if "credits.depleted" in active:
                to_clear.append("credits.depleted")
                active.discard("credits.depleted")
        else:
            if "credits.depleted" not in active:
                to_show.append(AgentNotice(
                    key="credits.depleted",
                    text="Credits depleted. Add funds with 'beam auth upgrade' or run on free models.",
                    level="error",
                    kind=CREDITS_NOTICE_KIND,
                ))
                active.add("credits.depleted")
    else:
        # Recovered
        if "credits.depleted" in active:
            to_clear.append("credits.depleted")
            active.discard("credits.depleted")
            to_show.append(AgentNotice(
                key="credits.restored",
                text="Credits restored.",
                level="success",
                kind="ttl",
                ttl_ms=CREDITS_RESTORED_TTL_MS,
            ))

    # Invariant: Never fire and clear the same key in one call, UNLESS it's a genuine band change
    if not is_band_change:
        to_clear = [k for k in to_clear if not any(n.key == k for n in to_show)]

    # Severity sort: credits.usage (info/warn) < credits.grant_spent (warn) < credits.depleted (error)
    _severity_weight = {
        "credits.usage": 1,
        "credits.grant_spent": 2,
        "credits.depleted": 3,
        "credits.restored": 4,
    }
    to_show.sort(key=lambda n: _severity_weight.get(n.key, 0))

    return to_show, to_clear
