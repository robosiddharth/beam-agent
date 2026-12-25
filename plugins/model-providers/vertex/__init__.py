"""Google Vertex AI provider profile: Gemini via Google Cloud's OpenAI-compatible endpoint.

Auth is OAuth2 (service-account JSON or ADC), not a static key: ``agent/vertex_adapter.py``
mints ``(token, base_url)`` and the token is passed as ``api_key``. ``auth_type="vertex"``
keeps it out of the api_key provider path so a credentials-file path is never mistaken for a key.
"""

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from providers import register_provider
from providers.base import ProviderProfile, _profile_user_agent

logger = logging.getLogger(__name__)


class VertexProfile(ProviderProfile):
    """Vertex AI — reuse Gemini's thinking_config translation and discover publisher models via GCP ADC."""

    def fetch_models(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 8.0,
    ) -> list[str] | None:
        """Discover Vertex Google publisher models via GCP ADC / Service Account Bearer token."""
        token = (api_key or "").strip()
        region = "global"
        try:
            from agent.vertex_adapter import _resolve_region, get_vertex_credentials
            if not token:
                token, _ = get_vertex_credentials()
            region = _resolve_region()
        except (ImportError, RuntimeError, ValueError, OSError) as exc:
            logger.debug("Vertex credential resolution failed: %s", exc)
        if not token:
            return None

        host = "aiplatform.googleapis.com" if region == "global" else f"{region}-aiplatform.googleapis.com"
        url = f"https://{host}/v1beta1/publishers/google/models?pageSize=300"

        from beam_cli.urllib_security import open_credentialed_url

        req = urllib.request.Request(url)
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header("Accept", "application/json")
        req.add_header("User-Agent", _profile_user_agent())
        try:
            with open_credentialed_url(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode())
        except (OSError, urllib.error.URLError, json.JSONDecodeError, ValueError) as exc:
            logger.debug("fetch_models(vertex): %s", exc)
            return None

        raw_models = data.get("publisherModels") or data.get("models") or []
        ids: list[str] = []
        for item in raw_models:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            # publishers/google/models/gemini-2.5-flash -> google/gemini-2.5-flash
            if "/models/" in name:
                model_slug = name.split("/models/", 1)[1].strip()
                if model_slug:
                    ids.append(f"google/{model_slug}")
        return ids or None

    def build_extra_body(self, *, session_id: str | None = None, **context: Any) -> dict[str, Any]:
        """Emit ``extra_body.google.thinking_config`` like the ``gemini`` provider's OpenAI-compat subpath."""
        from agent.transports.chat_completions import _build_gemini_thinking_config, _snake_case_gemini_thinking_config

        raw = _build_gemini_thinking_config(context.get("model") or "", context.get("reasoning_config"))
        thinking_config = _snake_case_gemini_thinking_config(raw) if raw else None
        return {"extra_body": {"google": {"thinking_config": thinking_config}}} if thinking_config else {}


vertex = VertexProfile(
    name="vertex", aliases=("google-vertex", "vertex-ai", "gcp-vertex", "vertexai"), api_mode="chat_completions",
    env_vars=(),  # OAuth2 via service account / ADC — not a static key env var
    base_url="https://aiplatform.googleapis.com",  # real base_url computed at runtime
    auth_type="vertex", default_aux_model="google/gemini-3.6-flash",
    supports_model_listing=True,
)

register_provider(vertex)
