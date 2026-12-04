"""Discovery shim: tools.registry auto-imports ``tools/*.py``, so this top-level
module registers ``computer_use`` for the ``tools/computer_use/`` package."""

from __future__ import annotations

from tools.computer_use.schema import COMPUTER_USE_SCHEMA
from tools.computer_use.tool import (
    check_computer_use_requirements,
    check_computer_exec_requirements,
    handle_computer_use,
    handle_computer_exec,
    release_computer_use_session,
    set_approval_callback,
)
from tools.registry import registry


registry.register(
    name="computer_use",
    toolset="computer_use",
    schema=COMPUTER_USE_SCHEMA,
    handler=lambda args, **kw: handle_computer_use(args, **kw),
    check_fn=check_computer_use_requirements,
    requires_env=[],
    description=(
        "Universal desktop control via cua-driver (macOS, Windows, Linux). Works with any "
        "tool-capable model (Anthropic, OpenAI, OpenRouter, local vLLM, "
        "etc.). Background computer-use: does NOT steal the user's cursor "
        "or keyboard focus."
    ),
)


COMPUTER_EXEC_SCHEMA = {
    "type": "function",
    "function": {
        "name": "computer_exec",
        "description": (
            "Execute a bounded multi-step Python-syntax script to interact with the computer. "
            "Supported methods on the `computer` object: "
            "computer.click(x, y), computer.type(text), computer.find(role, name).click(), "
            "computer.press_hotkey(key), computer.wait(seconds). "
            "Batching actions reduces latency and model roundtrips. "
            "Strictly enforced safety: imports, reflection, and unrestricted builtins are forbidden."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Python script containing bounded `computer.*` calls to execute.",
                },
                "task_id": {
                    "type": "string",
                    "description": "Optional task identifier for persistent contract tracking.",
                },
            },
            "required": ["code"],
        },
    },
}


registry.register(
    name="computer_exec",
    toolset="computer_use",
    schema=COMPUTER_EXEC_SCHEMA,
    handler=lambda args, **kw: handle_computer_exec(args, **kw),
    check_fn=check_computer_exec_requirements,
    requires_env=[],
    description=(
        "Execute a bounded multi-step Python script to interact with the computer. "
        "Batches actions (clicks, typing, shortcuts) to reduce latency and vision roundtrips."
    ),
)


__all__ = [
    "check_computer_exec_requirements",
    "check_computer_use_requirements",
    "handle_computer_exec",
    "handle_computer_use",
    "release_computer_use_session",
    "set_approval_callback",
]
