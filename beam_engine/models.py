"""Model metadata, context accounting and provider abstractions.

Context length is the number the whole turn budget hangs off: it is probed,
cached per endpoint, and repaired from provider errors when a probe is wrong.
Provider adapters register through ``ProviderRegistry`` so a new vendor lands
as a plugin rather than a branch in the loop.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    # Context / metadata
    "get_model_context_length": ("agent.model_metadata", "get_model_context_length"),
    "get_model_context_length_async": (
        "agent.model_metadata",
        "get_model_context_length_async",
    ),
    "fetch_model_metadata": ("agent.model_metadata", "fetch_model_metadata"),
    "fetch_endpoint_model_metadata": (
        "agent.model_metadata",
        "fetch_endpoint_model_metadata",
    ),
    "save_context_length": ("agent.model_metadata", "save_context_length"),
    "save_provider_context_length": (
        "agent.model_metadata",
        "save_provider_context_length",
    ),
    "get_cached_context_length": ("agent.model_metadata", "get_cached_context_length"),
    "get_next_probe_tier": ("agent.model_metadata", "get_next_probe_tier"),
    "parse_context_limit_from_error": (
        "agent.model_metadata",
        "parse_context_limit_from_error",
    ),
    "get_context_length_from_provider_error": (
        "agent.model_metadata",
        "get_context_length_from_provider_error",
    ),
    "is_output_cap_error": ("agent.model_metadata", "is_output_cap_error"),
    "is_local_endpoint": ("agent.model_metadata", "is_local_endpoint"),
    "detect_local_server_type": ("agent.model_metadata", "detect_local_server_type"),
    # Token estimates
    "estimate_tokens_rough": ("agent.model_metadata", "estimate_tokens_rough"),
    "estimate_messages_tokens_rough": (
        "agent.model_metadata",
        "estimate_messages_tokens_rough",
    ),
    "estimate_request_tokens_rough": (
        "agent.model_metadata",
        "estimate_request_tokens_rough",
    ),
    # Provider abstractions
    "ProviderBase": ("agent.provider_base", "ProviderBase"),
    "CatalogProviderBase": ("agent.provider_base", "CatalogProviderBase"),
    "ProviderRegistry": ("agent.provider_registry", "ProviderRegistry"),
    "configured_provider_name": ("agent.provider_registry", "configured_provider_name"),
    "is_available_safe": ("agent.provider_registry", "is_available_safe"),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
