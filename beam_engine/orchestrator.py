"""Core execution orchestrator for one Beam turn.

``agent.agent_loop`` does not exist in this tree. The turn loop is a facade
(``agent.turn_facade.TurnFacadeMixin``) plus phase siblings (``agent/turn_*.py``),
driven by ``agent.conversation_loop.run_conversation`` and owned by the
``run_agent.AIAgent`` object. This module is the stable layered name for that
surface so callers stop depending on which sibling currently holds a phase.

The per-conversation prompt cache is the invariant this loop protects: nothing
here mutates past context or swaps toolsets mid-turn except compression.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    "AIAgent": ("run_agent", "AIAgent"),
    "run_conversation": ("agent.conversation_loop", "run_conversation"),
    "TurnFacadeMixin": ("agent.turn_facade", "TurnFacadeMixin"),
    "record_cache_break": ("agent.conversation_loop", "record_cache_break"),
    "record_prompt_rebuild": ("agent.conversation_loop", "record_prompt_rebuild"),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
