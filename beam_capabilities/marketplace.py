"""Marketplace plugin catalog management.

``load_catalog`` reads the in-tree catalog; ``load_catalog_live`` layers the
fetched catalog over it and caches per profile home. Removed entries are
matched separately (``find_removed`` / ``match_removed``) so an uninstalled or
withdrawn plugin cannot silently reappear.

Catalog admission rules live in ``plugin-catalog/README.md`` and the developer
guide; they must stay identical.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    # Entries
    "PluginCatalogEntry": ("beam_cli.plugin_catalog", "PluginCatalogEntry"),
    "CatalogCapabilities": ("beam_cli.plugin_catalog", "CatalogCapabilities"),
    "RemovedEntry": ("beam_cli.plugin_catalog", "RemovedEntry"),
    "entry_from_mapping": ("beam_cli.plugin_catalog", "entry_from_mapping"),
    "entry_capability_summary": ("beam_cli.plugin_catalog", "entry_capability_summary"),
    # In-tree catalog
    "get_catalog_dir": ("beam_cli.plugin_catalog", "get_catalog_dir"),
    "load_catalog": ("beam_cli.plugin_catalog", "load_catalog"),
    "get_catalog_entry": ("beam_cli.plugin_catalog", "get_catalog_entry"),
    "search_catalog": ("beam_cli.plugin_catalog", "search_catalog"),
    "filter_entries": ("beam_cli.plugin_catalog", "filter_entries"),
    "in_tree_catalog_time": ("beam_cli.plugin_catalog", "in_tree_catalog_time"),
    "is_allowed_image_url": ("beam_cli.plugin_catalog", "is_allowed_image_url"),
    # Live / cached catalog
    "load_catalog_live": ("beam_cli.plugin_catalog", "load_catalog_live"),
    "get_live_catalog_entry": ("beam_cli.plugin_catalog", "get_live_catalog_entry"),
    "fetch_live_catalog": ("beam_cli.plugin_catalog", "fetch_live_catalog"),
    "invalidate_live_cache_for_home": (
        "beam_cli.plugin_catalog",
        "invalidate_live_cache_for_home",
    ),
    # Removed list
    "load_removed_list": ("beam_cli.plugin_catalog", "load_removed_list"),
    "live_removed_list": ("beam_cli.plugin_catalog", "live_removed_list"),
    "resolved_removed_entries": (
        "beam_cli.plugin_catalog",
        "resolved_removed_entries",
    ),
    "cached_removed_entries": ("beam_cli.plugin_catalog", "cached_removed_entries"),
    "find_removed": ("beam_cli.plugin_catalog", "find_removed"),
    "match_removed": ("beam_cli.plugin_catalog", "match_removed"),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
