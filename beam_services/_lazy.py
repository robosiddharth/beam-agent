"""PEP 562 lazy re-exports for this package's facades.

The service facades re-export names owned by modules that pull in heavy
third-party imports at module scope (FastAPI, sqlite, httpx) and, for cron,
run worker bootstrap on package import. A facade that imported them eagerly
would put all of that on the Desktop boot path and on every
``import beam_services``.

``make_getattr`` resolves a name on first access and caches it in the calling
module's globals, so repeated lookups are plain dict hits and nothing heavy is
imported until a caller actually asks for it.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any, Mapping


def make_getattr(
    exports: Mapping[str, tuple[str, str | None]],
    namespace: dict[str, Any],
    module_name: str,
):
    """Build a module-level ``__getattr__`` over ``{public: (module, attr)}``.

    ``attr=None`` re-exports the module object itself, for subsystems that have
    no single stable symbol to name.
    """

    def __getattr__(name: str) -> Any:
        try:
            source_module, attr = exports[name]
        except KeyError:
            raise AttributeError(f"module {module_name!r} has no attribute {name!r}") from None
        module = import_module(source_module)
        value = module if attr is None else getattr(module, attr)
        namespace[name] = value
        return value

    return __getattr__


def public_names(exports: Mapping[str, Any]) -> list[str]:
    """``__all__`` for a facade: sorted, deterministic, import-free."""
    return sorted(exports)
