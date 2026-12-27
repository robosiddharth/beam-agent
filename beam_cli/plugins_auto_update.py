"""Unattended plugin updates shared by the auto-apply switch and update-all routes."""

from __future__ import annotations

import logging
import threading
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any, Iterator

logger = logging.getLogger(__name__)

_LOCK_WAIT_SECONDS = 1.0
_lock_holders: dict[str, threading.local] = {}
_lock_holders_guard = threading.Lock()


def _pc():
    from beam_cli import plugins_cmd
    return plugins_cmd


def _holder(key: str) -> threading.local:
    with _lock_holders_guard:
        return _lock_holders.setdefault(key, threading.local())


@contextmanager
def plugin_update_lock(target: Path) -> Iterator[None]:
    """Hold the one-updater lock for the plugin at *target*."""
    from beam_cli.auth import _file_lock
    from beam_constants import get_beam_home

    lock = get_beam_home() / "cache" / "plugin-update-locks" / f"{target.name}.lock"
    stack = ExitStack()
    try:
        stack.enter_context(_file_lock(lock, _holder(str(lock)), _LOCK_WAIT_SECONDS, "plugin update busy"))
    except TimeoutError as exc:
        raise _pc().PluginOperationError(
            f"Plugin '{target.name}' is already being updated by another Beam process; "
            "nothing was changed. Try again when that update finishes."
        ) from exc
    with stack:
        yield


HELD_WITH_REF = "held with --ref (installed off the catalog pin); `beam plugins update {name}` moves it"


class HeldWithRef(Exception):
    """Raised when an unattended update finds the plugin held with ``--ref``."""


def held_with_ref(record: Any) -> bool:
    """True for a catalog install pinned by user ``--ref`` rather than the catalog pin."""
    block = record.get("catalog") if isinstance(record, dict) else None
    return isinstance(block, dict) and record.get("pinned") is True and not block.get("pin")


def unattended_gate(name: str, target: Path):
    """Unattended-update capability gate checked under the plugin's update lock."""
    from beam_cli.plugins_cmd_catalog import RepinConsentRequired, plugin_surface, surface_delta
    pc = _pc()
    if held_with_ref(pc._read_install_metadata().get(target.name)):
        raise HeldWithRef(HELD_WITH_REF.format(name=name))
    installed = plugin_surface(pc._read_manifest(target), target)

    def gate(manifest: dict, tree: Path) -> None:
        delta = surface_delta(installed, plugin_surface(manifest, tree))
        if delta:
            raise RepinConsentRequired(name, "", delta)

    return gate


def auto_update_state() -> dict[str, Any]:
    """``{"auto_apply", "check_hours"}`` for the active profile."""
    from beam_cli.plugins_cadence import auto_apply_enabled, check_interval_hours
    return {"auto_apply": auto_apply_enabled(), "check_hours": check_interval_hours()}


def set_auto_update(enabled: bool) -> dict[str, Any]:
    """Write ``plugins.auto_apply`` for the active profile and return the new state."""
    from beam_cli.config import is_managed, save_config
    from beam_constants import get_beam_home

    if is_managed():
        raise _pc().PluginOperationError(
            "This Beam install's configuration is managed by a package manager; set plugins.auto_apply there."
        )
    save_config(
        {"plugins": {"auto_apply": enabled}},
        merge_existing=True,
        preserve_keys={("plugins", "auto_apply")},
    )
    if enabled:
        _clear_check_marker(get_beam_home())
    return auto_update_state()


def _clear_check_marker(home: Path) -> None:
    from beam_cli.plugins_cadence import _MARKERS_DIR
    (home / _MARKERS_DIR / "last-run").unlink(missing_ok=True)
