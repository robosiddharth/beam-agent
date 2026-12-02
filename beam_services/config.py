"""Configuration and profile management.

Three loaders exist and they are not interchangeable — know which one you are
in (``beam_cli/AGENTS.md`` § Config system):

* ``load_config`` merges ``DEFAULT_CONFIG`` and is what most subcommands use.
* ``load_user_config_effective`` is presence-sensitive and used by the gateway
  runtime, cron and doctor.
* ``load_cli_config`` belongs to the CLI only.

Every write of ``config.yaml`` goes through ``atomic_config_write`` or the
explicit ``atomic_config_replace`` full-state path; nothing else may touch a
config path, because both preserve comments and key order and fail closed on an
unreadable file.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    # Config read
    "load_config": ("beam_cli.config", "load_config"),
    "read_raw_config": ("beam_cli.config", "read_raw_config"),
    "read_user_config_raw": ("beam_cli.config", "read_user_config_raw"),
    "cfg_get": ("beam_cli.config", "cfg_get"),
    "get_config_path": ("beam_cli.config", "get_config_path"),
    "get_env_path": ("beam_cli.config", "get_env_path"),
    "get_project_root": ("beam_cli.config", "get_project_root"),
    "ensure_beam_home": ("beam_cli.config", "ensure_beam_home"),
    "seed_config_file": ("beam_cli.config", "seed_config_file"),
    "ConfigIssue": ("beam_cli.config", "ConfigIssue"),
    "validate_config_structure": ("beam_cli.config", "validate_config_structure"),
    "InvalidUserConfigError": ("beam_cli.config", "InvalidUserConfigError"),
    "migrate_config": ("beam_cli.config", "migrate_config"),
    # Config write (the only two legal writers)
    "atomic_config_write": ("beam_cli.config", "atomic_config_write"),
    "atomic_config_replace": ("beam_cli.config", "atomic_config_replace"),
    "require_readable_config_before_write": (
        "beam_cli.config",
        "require_readable_config_before_write",
    ),
    # Profiles
    "ProfileInfo": ("beam_cli.profiles", "ProfileInfo"),
    "list_profiles": ("beam_cli.profiles", "list_profiles"),
    "profiles_to_serve": ("beam_cli.profiles", "profiles_to_serve"),
    "profile_exists": ("beam_cli.profiles", "profile_exists"),
    "get_profile_dir": ("beam_cli.profiles", "get_profile_dir"),
    "create_profile": ("beam_cli.profiles", "create_profile"),
    "delete_profile": ("beam_cli.profiles", "delete_profile"),
    "rename_profile": ("beam_cli.profiles", "rename_profile"),
    "export_profile": ("beam_cli.profiles", "export_profile"),
    "import_profile": ("beam_cli.profiles", "import_profile"),
    "get_active_profile": ("beam_cli.profiles", "get_active_profile"),
    "set_active_profile": ("beam_cli.profiles", "set_active_profile"),
    "get_active_profile_name": ("beam_cli.profiles", "get_active_profile_name"),
    "current_profile_name": ("beam_cli.profiles", "current_profile_name"),
    "validate_profile_name": ("beam_cli.profiles", "validate_profile_name"),
    "normalize_profile_name": ("beam_cli.profiles", "normalize_profile_name"),
    "profile_is_standalone": ("beam_cli.profiles", "profile_is_standalone"),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
