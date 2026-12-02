"""Skills hub, index discovery and bundled-skill sync.

``TapsManager`` owns the installed taps; ``unified_search`` fans a query across
every configured source and merges the results. ``sync_skills`` seeds the
bundled library into the active profile, idempotently.

Skill slash commands inject as a user message, never into the system prompt —
that would break the cached prefix for the rest of the conversation.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    # Hub / taps
    "TapsManager": ("tools.skills_hub", "TapsManager"),
    "HubLockFile": ("tools.skills_hub", "HubLockFile"),
    "ensure_hub_dirs": ("tools.skills_hub", "ensure_hub_dirs"),
    "append_audit_log": ("tools.skills_hub", "append_audit_log"),
    "skills_hub_http_session": ("tools.skills_hub", "skills_hub_http_session"),
    # Index discovery
    "unified_search": ("tools.skills_hub_search", "unified_search"),
    "parallel_search_sources": ("tools.skills_hub_search", "parallel_search_sources"),
    "create_source_router": ("tools.skills_hub_search", "create_source_router"),
    # Bundled sync
    "sync_skills": ("tools.skills_sync", "sync_skills"),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
