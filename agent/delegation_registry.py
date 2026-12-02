"""Delegation provider registry."""

from __future__ import annotations

import logging
import re
from typing import Any, Mapping, Optional

from agent.delegation_provider import DelegationProvider, DelegationRouteError
from agent.provider_registry import ProviderRegistry, is_available_safe, lower_key

logger = logging.getLogger(__name__)

DEFAULT_BACKEND = "default"

_registry: ProviderRegistry[DelegationProvider] = ProviderRegistry(
    label="Delegation", provider_cls=DelegationProvider, logger=logger, normalize=lower_key,
)
_registry.export(globals())

_BUNDLED_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def configured_backend(config: Mapping[str, Any]) -> str:
    """``delegation.backend`` normalized; blank/non-string means ``default``."""
    raw = config.get("backend") if isinstance(config, Mapping) else None
    return lower_key(raw) if isinstance(raw, str) and raw.strip() else DEFAULT_BACKEND


_first_use: dict[str, DelegationProvider] = {}


class _BundledRegistrar:
    def __init__(self, name: str) -> None:
        self.name = name

    def register_delegation_provider(self, provider: DelegationProvider) -> None:
        _first_use[self.name] = provider


def _bundled_disabled(name: str) -> bool:
    from beam_cli.plugins_discovery import _get_disabled_plugins
    return bool({name, f"delegation/{name}"} & _get_disabled_plugins())


def _load_bundled(name: str) -> Optional[DelegationProvider]:
    from beam_cli.plugins import get_bundled_plugins_dir
    from plugins import plugin_loader
    if not _BUNDLED_NAME_RE.match(name) or _bundled_disabled(name):
        return None
    if name in _first_use:
        return _first_use[name]
    plugin_dir = get_bundled_plugins_dir() / "delegation" / name
    if not (plugin_dir / "plugin.yaml").is_file():
        return None
    package = f"{plugin_loader.__package__}.delegation"
    try:
        module = plugin_loader.load_plugin_module(
            f"{package}.{name.replace('-', '_')}", plugin_dir, parents=(plugin_loader.__package__, package),
            logger=logger)
    except Exception as exc:  # health: allow BLE001 -- a broken strategy fails closed with its reason, never the tool
        logger.warning("Bundled delegation strategy '%s' failed to import: %s", name, exc)
        return None
    if module is None:
        return None
    module.register(_BundledRegistrar(name))
    return _first_use.get(name)


def _available(provider: Optional[DelegationProvider]) -> bool:
    return provider is not None and is_available_safe(
        provider, logger, "delegation provider %s.is_available() raised %s")


def _usable(name: str) -> Optional[DelegationProvider]:
    registered = _registry.get_provider(name)
    if _available(registered):
        return registered
    bundled = _load_bundled(name)
    if _available(bundled):
        return bundled
    if registered is None and bundled is None:
        from beam_cli.plugins import discover_plugins
        discover_plugins()
        registered = _registry.get_provider(name)
        if _available(registered):
            return registered
    return None


def backend_status(name: str) -> tuple[Optional[DelegationProvider], str]:
    """``(provider, "")`` when backend ``name`` can run here, else ``(provider or None, reason)``."""
    provider = _usable(name)
    if provider is not None:
        return provider, ""
    registered = _registry.get_provider(name)
    if registered is None and name == DEFAULT_BACKEND:
        return None, (
            "No default delegation strategy is available: the bundled plugin delegation/default is "
            "disabled. Remove it from plugins.disabled in config.yaml."
        )
    if registered is None:
        return None, (
            f"Delegation backend '{name}' is not installed: no enabled plugin provides it. "
            f"Install or enable the plugin that does, or switch back to the default backend."
        )
    return registered, (
        f"Delegation backend '{name}' is unavailable here (its plugin reports it cannot run). "
        f"Fix its setup, or switch back to the default backend."
    )


def get_active_provider(config: Mapping[str, Any]) -> DelegationProvider:
    """The provider ``config`` selects; ``default`` when unset."""
    provider, reason = backend_status(configured_backend(config))
    if reason or provider is None:
        raise DelegationRouteError(f"{reason} No subagent was started.")
    return provider
