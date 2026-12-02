"""Beam services: headless local services, IPC gateway and state.

Layered entry point for everything that *runs and remembers*: the ``serve``
backend and its JSON-RPC bridge, session state, the cron scheduler,
configuration/profiles, and process lifecycle.

Importing this package is cheap by design — see ``_lazy``. In particular it
never boots the cron worker or constructs the FastAPI app.

The legacy modules (``beam_cli/``, ``tui_gateway/``, ``cron/``,
``beam_state*.py``) remain the implementation and stay importable unchanged.
"""

from __future__ import annotations

from importlib import import_module

from ._lazy import make_getattr
from .config import _EXPORTS as _CONFIG
from .gateway import _EXPORTS as _GATEWAY
from .process import _EXPORTS as _PROCESS
from .scheduler import _EXPORTS as _SCHEDULER
from .state import _EXPORTS as _STATE

_SUBMODULES = ("gateway", "state", "scheduler", "config", "process")

_EXPORTS: dict[str, tuple[str, str | None]] = {}
for _part in (_GATEWAY, _STATE, _SCHEDULER, _CONFIG, _PROCESS):
    _EXPORTS.update(_part)
del _part

__all__ = sorted({*_SUBMODULES, *_EXPORTS})

_lazy_getattr = make_getattr(_EXPORTS, globals(), __name__)


def __getattr__(name: str):
    if name in _SUBMODULES:
        module = import_module(f"{__name__}.{name}")
        globals()[name] = module
        return module
    return _lazy_getattr(name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
