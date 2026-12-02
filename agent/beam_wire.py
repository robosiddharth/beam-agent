"""Automatic wire selection for Beam provider."""
from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

GMI_NATIVE_WIRE_CLEARED = False


def classify_upstream(response: Any) -> Optional[str]:
    """Classify the upstream provider from response metadata or ID prefixes."""
    if response is None:
        return None
    provider = getattr(response, "provider", None)
    resp_id = str(getattr(response, "id", "") or "")
    if provider:
        return "openrouter"
    if resp_id.startswith("gen-"):
        return "openrouter"
    if resp_id.startswith("msg_"):
        return "gmi"
    return None


def wire_for_upstream(upstream: Optional[str]) -> str:
    """Return the wire protocol for the given upstream classifier."""
    if upstream == "gmi" and GMI_NATIVE_WIRE_CLEARED:
        return "anthropic_messages"
    return "chat_completions"


def maybe_switch_wire_after_first_response(agent: Any, response: Any, api_call_count: int) -> bool:
    """Decide and schedule wire switch once after the first response."""
    if api_call_count != 1:
        return False
    if getattr(agent, "_beam_wire_decided", False):
        return False
    if getattr(agent, "provider", None) != "beam":
        return False
    model = getattr(agent, "model", "") or ""
    if not model.startswith("anthropic/"):
        return False

    try:
        from beam_cli import providers as _providers
        configured_wire = _providers._beam_anthropic_wire()
    except Exception:
        configured_wire = "auto"

    if configured_wire != "auto":
        return False

    upstream = classify_upstream(response)
    target_wire = wire_for_upstream(upstream)
    current_wire = getattr(agent, "api_mode", "chat_completions")

    if target_wire != current_wire:
        agent._beam_wire_pending = target_wire
        agent._beam_wire_decided = True
        return True

    agent._beam_wire_decided = True
    return False


def apply_pending_wire_switch(agent: Any) -> bool:
    """Apply any scheduled wire switch to the agent."""
    pending = getattr(agent, "_beam_wire_pending", None)
    if not pending:
        return False

    agent._beam_wire_pending = None
    try:
        from agent.agent_runtime_helpers import switch_model
        switch_model(
            agent,
            getattr(agent, "model", ""),
            getattr(agent, "provider", ""),
            api_key=getattr(agent, "api_key", ""),
            base_url=getattr(agent, "base_url", ""),
            api_mode=pending,
        )
        agent.api_mode = pending
        agent._beam_wire_decided = True
        return True
    except Exception as exc:
        logger.debug("Wire switch failed: %s", exc)
        agent._beam_wire_decided = True
        return False
