"""Tool execution registry and the sandbox boundary.

``ToolRegistry`` / ``discover_builtin_tools`` own which tools exist and whether
each one is reachable this session (``check_fn`` answers availability, never
per-session surface). ``tool_error`` / ``tool_result`` are the only shapes a
tool may return.

The sandbox half is the code-execution boundary: ``execute_code`` runs in a
child interpreter whose environment is built by ``tools.code_execution_env``
(secret scrubbing, PYTHONPATH hygiene, UTF-8 forcing), and ``approval`` is the
gate every dangerous call crosses.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    # Registry
    "ToolRegistry": ("tools.registry", "ToolRegistry"),
    "ToolEntry": ("tools.registry", "ToolEntry"),
    "discover_builtin_tools": ("tools.registry", "discover_builtin_tools"),
    "tool_error": ("tools.registry", "tool_error"),
    "tool_result": ("tools.registry", "tool_result"),
    "no_cache_check_fn": ("tools.registry", "no_cache_check_fn"),
    "check_fn_cache_scope": ("tools.registry", "check_fn_cache_scope"),
    "invalidate_check_fn_cache": ("tools.registry", "invalidate_check_fn_cache"),
    "get_cached_check_fn_result": ("tools.registry", "get_cached_check_fn_result"),
    # Sandbox / code execution
    "check_sandbox_requirements": (
        "tools.code_execution_tool",
        "check_sandbox_requirements",
    ),
    "execute_code": ("tools.code_execution_tool", "execute_code"),
    "build_execute_code_schema": (
        "tools.code_execution_tool",
        "build_execute_code_schema",
    ),
    "code_execution_env": ("tools.code_execution_env", None),
    # Terminal
    "terminal_tool": ("tools.terminal_tool", "terminal_tool"),
    "check_terminal_requirements": (
        "tools.terminal_tool",
        "check_terminal_requirements",
    ),
    # Approval gate
    "is_approved": ("tools.approval", "is_approved"),
    "submit_pending": ("tools.approval", "submit_pending"),
    "approve_session": ("tools.approval", "approve_session"),
    "has_blocking_approval": ("tools.approval", "has_blocking_approval"),
    "pending_gateway_approval_count": (
        "tools.approval",
        "pending_gateway_approval_count",
    ),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
