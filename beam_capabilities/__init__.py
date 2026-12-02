"""Beam capabilities: tools, skills, MCP and the marketplace catalog.

Layered entry point for everything the agent can *do*: the tool registry and
its sandbox, the skills hub, MCP clients/OAuth, and plugin-catalog management.

Importing this package is cheap by design — see ``_lazy``. It never walks the
tool tree or opens an MCP transport until a caller asks for a name.

The legacy modules (``tools/``, ``beam_cli/plugin_catalog.py``) remain the
implementation and stay importable unchanged.
"""

from __future__ import annotations

from importlib import import_module

from ._lazy import make_getattr
from .marketplace import _EXPORTS as _MARKETPLACE
from .mcp import _EXPORTS as _MCP
from .skills import _EXPORTS as _SKILLS
from .tools import _EXPORTS as _TOOLS

_SUBMODULES = ("tools", "skills", "mcp", "marketplace")

_EXPORTS: dict[str, tuple[str, str | None]] = {}
for _part in (_TOOLS, _SKILLS, _MCP, _MARKETPLACE):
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
