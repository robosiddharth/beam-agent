"""Process lifecycle, spawn identity and orphan reaping.

One machine runs a desktop app, a headless backend per profile, MCP helpers and
PTY children. Identity here is a ``(pid, start_time)`` spawn tag, never a bare
PID and never an argv substring: PIDs are recycled and argv is attacker-shaped.

The ledger records who spawned whom so a dead parent's children can be reaped
without touching another install's runtime.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    "install_id": ("beam_cli.process_identity", "install_id"),
    "SpawnTag": ("beam_cli.process_identity", "SpawnTag"),
    "build_spawn_tag": ("beam_cli.process_identity", "build_spawn_tag"),
    "parse_spawn_tag": ("beam_cli.process_identity", "parse_spawn_tag"),
    "spawn_env": ("beam_cli.process_identity", "spawn_env"),
    "LedgerEntry": ("beam_cli.process_identity", "LedgerEntry"),
    "register_self": ("beam_cli.process_identity", "register_self"),
    "register_child": ("beam_cli.process_identity", "register_child"),
    "ledger_entries": ("beam_cli.process_identity", "ledger_entries"),
    "is_desktop_owned_backend": ("beam_cli.process_identity", "is_desktop_owned_backend"),
    "spawner_is_dead": ("beam_cli.process_identity", "spawner_is_dead"),
    "reap_orphaned_backend_owner": (
        "beam_cli.process_identity",
        "reap_orphaned_backend_owner",
    ),
    "reap_orphaned_mcp_helpers": (
        "beam_cli.process_identity",
        "reap_orphaned_mcp_helpers",
    ),
    "attach_self_to_kill_on_close_job": (
        "beam_cli.process_identity",
        "attach_self_to_kill_on_close_job",
    ),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
