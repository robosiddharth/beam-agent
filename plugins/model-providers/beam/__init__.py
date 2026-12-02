"""Beam Portal provider profile."""

from __future__ import annotations

import logging
from typing import Any

from beam_cli.version_info import get_version_info
from providers import register_provider
from providers.base import ProviderProfile

logger = logging.getLogger(__name__)


class BeamProfile(ProviderProfile):
    """Beam Portal provider profile — OpenAI-compatible gateway with reasoning controls."""

    def build_api_kwargs_extras(
        self,
        *,
        reasoning_config: dict | None = None,
        supports_reasoning: bool = True,
        model: str | None = None,
        **context: Any,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if not supports_reasoning:
            return {}, {}

        if reasoning_config is None:
            return {"reasoning": {"enabled": True, "effort": "medium"}}, {}

        if not isinstance(reasoning_config, dict):
            return {}, {}

        # Preserve caller config without mutation
        cfg = dict(reasoning_config)

        if cfg.get("enabled") is False:
            caps = None
            try:
                import beam_cli.models as models_mod
                cache = getattr(models_mod, "_beam_reasoning_caps_cache", None)
                if isinstance(cache, dict) and model:
                    caps = cache.get(model)
            except Exception:
                pass

            if caps is None:
                try:
                    from beam_cli.models_reasoning_caps import beam_model_reasoning_capabilities
                    caps = beam_model_reasoning_capabilities(model)
                except Exception:
                    pass

            # Only forward disable if the catalog confirms reasoning is supported AND not mandatory
            if (
                isinstance(caps, dict)
                and caps.get("supports_reasoning") is True
                and not caps.get("mandatory", False)
            ):
                return {"reasoning": {"enabled": False}}, {}

            return {}, {}

        return {"reasoning": cfg}, {}


beam = BeamProfile(
    name="beam",
    aliases=("nous", "beam-portal"),
    display_name="Beam",
    description="Beam Portal — unified inference platform",
    signup_url="https://beam.eco",
    env_vars=("BEAM_API_KEY",),
    base_url="https://api.beam.eco/v1",
    models_url="https://api.beam.eco/v1/models",
    auth_type="api_key",
    default_headers={
        "HTTP-Referer": "https://beam.eco",
        "X-Title": "Beam",
        "User-Agent": f"BeamAgent/{get_version_info().base_version}",
    },
)

register_provider(beam)
