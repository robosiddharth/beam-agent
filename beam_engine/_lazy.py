"""PEP 562 lazy re-exports for this package's facades.

The engine facades re-export names owned by modules that pull in heavy
third-party imports at module scope (provider SDKs, sqlite, httpx). A facade
that imported them eagerly would put all of that on the Desktop boot path and
on every ``import beam_engine``.

``make_getattr`` resolves a name on first access and caches it in the calling
module's globals, so repeated lookups are plain dict hits and nothing heavy is
imported until a caller actually asks for it.
"""

from __future__ import annotations

from beam_services._lazy import make_getattr, public_names

__all__ = ["make_getattr", "public_names"]
