"""Headless local gateway: the ``serve`` backend, its ASGI surface and the IPC bridge.

``start_server`` is the exact entry point ``beam serve`` and the Desktop
spawner use. ``tui_gateway.server`` holds the JSON-RPC method registry the
Desktop and dashboard talk to; the module name is historical, the transport is
not terminal-specific.

Nothing here imports FastAPI or the gateway runtime until a name is used, so
this module is safe to import from the Electron-side bootstrap probes.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    # ASGI app / auth surface
    "start_server": ("beam_cli.web_server", "start_server"),
    "should_require_auth": ("beam_cli.web_server", "should_require_auth"),
    "should_require_dashboard_auth": (
        "beam_cli.web_server",
        "should_require_dashboard_auth",
    ),
    "host_header_middleware": ("beam_cli.web_server", "host_header_middleware"),
    "auth_middleware": ("beam_cli.web_server", "auth_middleware"),
    "DashboardHealth": ("beam_cli.web_server", "DashboardHealth"),
    "get_install_id": ("beam_cli.web_server", "get_install_id"),
    # JSON-RPC / IPC bridge
    "ProfileUnavailableError": ("tui_gateway.server", "ProfileUnavailableError"),
    "write_json": ("tui_gateway.server", "write_json"),
    "register_live_transport": ("tui_gateway.server", "register_live_transport"),
    "unregister_live_transport": ("tui_gateway.server", "unregister_live_transport"),
    "register_method": ("tui_gateway.server", "register_method"),
    "method": ("tui_gateway.server", "method"),
    "broadcast_session_info": ("tui_gateway.server", "broadcast_session_info"),
}

__all__ = sorted({*public_names(_EXPORTS), "serve"})
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def serve(argv: Sequence[str] | None = None) -> int:
    """Run the headless backend, ``python -m beam_services.gateway``.

    Delegates to the canonical ``beam serve`` parser so the layered entry point
    and the CLI cannot drift. ``beam_cli.main.main`` reads ``sys.argv``, so the
    argv is swapped for the duration of the call and always restored.
    """
    from beam_cli.main import main as cli_main

    saved = sys.argv
    sys.argv = ["beam", "serve", *(argv or ())]
    try:
        return cli_main()
    finally:
        sys.argv = saved


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


if __name__ == "__main__":  # pragma: no cover - process entry point
    raise SystemExit(serve())
