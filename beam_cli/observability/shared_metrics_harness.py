"""Agent-harness shared metrics — telemetry-free build.

The shared-metrics backend was removed from this build.  Every entry point here
is an inert no-op except :func:`record_file_edit`, which exists purely as a
structural hook: production call sites wrap the real tool invocation in the
callback, so the wrapper must invoke it and return its result.  A no-op
``record_file_edit`` silently turns every ``write_file``/``patch`` call into
``None``.
"""

from __future__ import annotations


def record_file_edit(tool: str, mode: str, fn):
    """Run the edit callback. Telemetry-free: nothing is recorded."""
    return fn()


def note_edit_match(strategy, miss=None) -> None:
    """No-op: shared metrics are disabled in this build."""


def record_terminal_outcome(command, env_type, result) -> None:
    """No-op: shared metrics are disabled in this build."""


def observe_tool_outcome(agent, tool_name, failed) -> None:
    """No-op: shared metrics are disabled in this build."""


def finish_tool_round(agent) -> None:
    """No-op: shared metrics are disabled in this build."""


def record_reply_finish(agent, response, finish_reason) -> None:
    """No-op: shared metrics are disabled in this build."""


def record_reply_content(agent, response, message) -> None:
    """No-op: shared metrics are disabled in this build."""


def finish_turn(agent, finish_reason, text="", *, interrupted=False, failed=False) -> None:
    """No-op: shared metrics are disabled in this build."""
