"""Memory, runtime context and the working-directory scope for a turn.

Two different things live here on purpose:

* ``MemoryManager`` / ``MemoryProvider`` own durable recall and the memory
  context block. Providers are per-session and profile-scoped.
* ``agent.runtime_cwd`` owns the turn's working directory. It is a contextvar
  because one process serves many profiles and many concurrent turns: an
  unbound read silently resolves to the launch profile's cwd.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    # Durable memory
    "MemoryManager": ("agent.memory_manager", "MemoryManager"),
    "MemoryProvider": ("agent.memory_provider", "MemoryProvider"),
    "RecallStatus": ("agent.memory_provider", "RecallStatus"),
    "is_core_memory_provider": ("agent.memory_provider", "is_core_memory_provider"),
    "is_trivial_prompt": ("agent.memory_provider", "is_trivial_prompt"),
    "build_memory_context_block": ("agent.memory_manager", "build_memory_context_block"),
    "sanitize_context": ("agent.memory_manager", "sanitize_context"),
    "inject_memory_provider_tools": ("agent.memory_manager", "inject_memory_provider_tools"),
    "memory_provider_tools_enabled": (
        "agent.memory_manager",
        "memory_provider_tools_enabled",
    ),
    "memory_provider_tools_exposed": (
        "agent.memory_manager",
        "memory_provider_tools_exposed",
    ),
    "normalize_tool_schema": ("agent.memory_manager", "normalize_tool_schema"),
    # Runtime context
    "resolve_agent_cwd": ("agent.runtime_cwd", "resolve_agent_cwd"),
    "resolve_context_cwd": ("agent.runtime_cwd", "resolve_context_cwd"),
    "scope_terminal_cwd": ("agent.runtime_cwd", "scope_terminal_cwd"),
    "scoped_session_cwd": ("agent.runtime_cwd", "scoped_session_cwd"),
    "set_session_cwd": ("agent.runtime_cwd", "set_session_cwd"),
    "clear_session_cwd": ("agent.runtime_cwd", "clear_session_cwd"),
    "reset_session_cwd": ("agent.runtime_cwd", "reset_session_cwd"),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
