"""Session state, persistence and storage health.

``SessionDB`` is the facade over the SQLite session store; ``AsyncSessionDB``
is its async wrapper. The store is profile-scoped: every entry point here must
be handed a profile home rather than reading the process environment, because
one backend serves every profile.

Storage health lives beside it (``beam_state_health``) because a corrupt or
deleted WAL is a startup-blocking condition, not a per-query error.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    # Facade
    "SessionDB": ("beam_state", "SessionDB"),
    "AsyncSessionDB": ("beam_state", "AsyncSessionDB"),
    "SessionResumeTooLargeError": ("beam_state", "SessionResumeTooLargeError"),
    "SessionExportTooLargeError": ("beam_state", "SessionExportTooLargeError"),
    "format_session_db_unavailable": ("beam_state", "format_session_db_unavailable"),
    "divert_session_transcript_jsonl": ("beam_state", "divert_session_transcript_jsonl"),
    "resolved_max_resume_messages": ("beam_state", "resolved_max_resume_messages"),
    "resolved_max_export_messages": ("beam_state", "resolved_max_export_messages"),
    # Storage health
    "is_structural_corruption_error": (
        "beam_state_health",
        "is_structural_corruption_error",
    ),
    "mark_storage_corrupt": ("beam_state_health", "mark_storage_corrupt"),
    "note_storage_error": ("beam_state_health", "note_storage_error"),
    "storage_state": ("beam_state_health", "storage_state"),
    "storage_corrupt_reason": ("beam_state_health", "storage_corrupt_reason"),
    "reset_storage_state": ("beam_state_health", "reset_storage_state"),
    # Repair / durability
    "preflight_db_writability": ("beam_state_repair", "preflight_db_writability"),
    "apply_durability_barriers": ("beam_state_repair", "apply_durability_barriers"),
    "state_db_has_structural_damage": (
        "beam_state_repair",
        "state_db_has_structural_damage",
    ),
    "repair_state_db_schema": ("beam_state_repair", "repair_state_db_schema"),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
