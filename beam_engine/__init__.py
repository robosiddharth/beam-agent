"""Beam engine: the cognitive loop and its execution orchestrator.

Layered entry point for everything that *thinks*: the turn orchestrator, prompt
assembly, memory/recall, runtime cwd scope, and model metadata/provider
resolution.

Importing this package is cheap by design. Every symbol is resolved on first
access through ``__getattr__`` (see ``_lazy``), so the Desktop boot path and
``python -c "import beam_engine"`` never construct an agent runtime.

The legacy modules (``run_agent``, ``agent/``) remain the implementation and
stay importable unchanged; this package is the stable surface above them.
"""

from __future__ import annotations

from importlib import import_module

from ._lazy import make_getattr
from .memory import _EXPORTS as _MEMORY
from .models import _EXPORTS as _MODELS
from .orchestrator import _EXPORTS as _ORCHESTRATOR
from .prompting import _EXPORTS as _PROMPTING

_SUBMODULES = ("orchestrator", "prompting", "memory", "models")

_EXPORTS: dict[str, tuple[str, str | None]] = {}
for _part in (_ORCHESTRATOR, _PROMPTING, _MEMORY, _MODELS):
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
