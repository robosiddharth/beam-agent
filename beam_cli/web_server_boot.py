"""Boot-time module warming and lazy signal-handler helpers for ``beam serve``.

Kept in a sibling module to keep ``beam_cli/web_server.py`` under the file-size
ratchet while ensuring all heavy backend modules are warmed single-threaded
before ``uvicorn`` starts its event loop.
"""

from __future__ import annotations

import logging

_log = logging.getLogger(__name__)

# Deterministic ordered set of heavy modules used by the live event loop,
# background lifespan workers, and initial /api/ws RPC burst.
HEAVY_BACKEND_MODULES: tuple[str, ...] = (
    "beam_cli.gateway",
    "beam_cli.auth",
    "beam_cli.copilot_auth",
    "beam_cli.runtime_provider",
    "beam_cli.skin_engine",
    "beam_cli.inventory",
    "beam_cli.model_switch",
    "gateway.code_skew",
    "tui_gateway.server",
    "tui_gateway.methods_groups",
    "cron.scheduler_provider",
    "beam_cli.dashboard_procs",
    "beam_cli.local_runtime.bootstrap",
    "beam_cli.free_tier_bootstrap",
    "agent.jiter_preload",
)


def _ping_startup_watchdog() -> None:
    try:
        from beam_cli.beam_startup_watchdog import report_startup_progress

        report_startup_progress()
    except (ImportError, OSError, RuntimeError):
        _log.debug("startup watchdog progress ping skipped", exc_info=True)


def warm_backend_modules() -> None:
    """Synchronously pre-import heavy backend modules before the event loop starts.

    Running this once, single-threaded, prior to ``_serve()`` prevents CPython
    GIL/import-lock races (e.g. ``KeyError: 'utils'``) and ensures no heavy
    module import stalls ``BEAM_BACKEND_READY`` -> ``/api/ws`` ``gateway.ready``.
    """
    _ping_startup_watchdog()
    for mod in HEAVY_BACKEND_MODULES:
        try:
            __import__(mod)
        except Exception:  # health: allow BLE001 -- best-effort pre-warm; missing optional module fails at call time
            _log.debug("warm_backend_modules: failed to import %s", mod, exc_info=True)
    _ping_startup_watchdog()


def safe_install_exit_flush_signal_handlers() -> None:
    """Install exit-flush signal handlers without importing ``tui_gateway.server``."""
    try:
        from tui_gateway.session_reaper import install_exit_flush_signal_handlers

        install_exit_flush_signal_handlers()
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        _log.debug("exit-flush signal handlers not installed: %s", exc)
