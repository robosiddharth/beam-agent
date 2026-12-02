"""Prompt assembly and the cognitive scaffold around it.

``build_system_prompt`` is the single composition point: skills, memory
guidance, context files, environment hints and the SOUL/persona layer all fold
into one string so the cached prefix stays byte-stable across a conversation.
Anything that would change that string mid-session belongs behind a
next-session boundary, not in here.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    "build_system_prompt": ("agent.prompt_builder", "build_system_prompt"),
    "build_skills_system_prompt": ("agent.prompt_builder", "build_skills_system_prompt"),
    "build_context_files_prompt": ("agent.prompt_builder", "build_context_files_prompt"),
    "build_environment_hints": ("agent.prompt_builder", "build_environment_hints"),
    "build_memory_guidance": ("agent.prompt_builder", "build_memory_guidance"),
    "execution_guidance_text": ("agent.prompt_builder", "execution_guidance_text"),
    "discover_context_files": ("agent.prompt_builder", "discover_context_files"),
    "load_soul_md": ("agent.prompt_builder", "load_soul_md"),
    "drain_truncation_warnings": ("agent.prompt_builder", "drain_truncation_warnings"),
    "clear_skills_system_prompt_cache": (
        "agent.prompt_builder",
        "clear_skills_system_prompt_cache",
    ),
    "format_steer_marker": ("agent.prompt_builder", "format_steer_marker"),
    "steer_user_row": ("agent.prompt_builder", "steer_user_row"),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
