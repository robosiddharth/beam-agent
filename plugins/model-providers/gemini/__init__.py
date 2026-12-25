"""Google Gemini (AI Studio) provider profile.

Reports api_mode="chat_completions" but runs on GeminiNativeClient; this
profile carries auth/endpoint metadata and the thinking_config translation hook.
"""

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from providers import register_provider
from providers.base import ProviderProfile, _profile_user_agent

logger = logging.getLogger(__name__)


class GeminiProfile(ProviderProfile):
    """Gemini — translate reasoning_config to thinking_config in extra_body."""

    def fetch_models(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 8.0,
    ) -> list[str] | None:
        """Fetch Gemini models sending ``x-goog-api-key`` (native AI Studio) or Bearer for proxies."""
        if not self.supports_model_listing:
            return None
        effective_base = (base_url or self.base_url or "").strip().rstrip("/")
        if not effective_base:
            return None
        url = f"{effective_base}/models?pageSize=1000" if "generativelanguage.googleapis.com" in effective_base else f"{effective_base}/models"

        from beam_cli.urllib_security import open_credentialed_url

        req = urllib.request.Request(url)
        if api_key:
            req.add_header("x-goog-api-key", api_key)
        req.add_header("Accept", "application/json")
        req.add_header("User-Agent", _profile_user_agent())
        try:
            with open_credentialed_url(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode())
        except (OSError, urllib.error.URLError, json.JSONDecodeError, ValueError) as exc:
            logger.debug("fetch_models(gemini): %s", exc)
            return None

        if isinstance(data, dict) and isinstance(data.get("models"), list):
            ids: list[str] = []
            for item in data["models"]:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip().removeprefix("models/")
                if name:
                    ids.append(name)
            return ids or None

        items = data if isinstance(data, list) else data.get("data", [])
        from beam_cli.chat_catalog import chat_catalog_ids
        return chat_catalog_ids(items)

    def build_extra_body(self, *, session_id: str | None = None, **context: Any) -> dict[str, Any]:
        """Native: ``thinking_config``; OpenAI-compat /openai subpath:
        ``extra_body.google.thinking_config`` (snake_case)."""
        from agent.transports.chat_completions import (
            _build_gemini_thinking_config,
            _is_gemini_openai_compat_base_url,
            _snake_case_gemini_thinking_config,
        )

        raw = _build_gemini_thinking_config(context.get("model") or "", context.get("reasoning_config"))
        if not raw:
            return {}
        if self.name == "gemini" and _is_gemini_openai_compat_base_url(context.get("base_url") or self.base_url):
            thinking_config = _snake_case_gemini_thinking_config(raw)
            return {"extra_body": {"google": {"thinking_config": thinking_config}}} if thinking_config else {}
        return {"thinking_config": raw}


gemini = GeminiProfile(
    name="gemini", aliases=("google", "google-gemini", "google-ai-studio"), api_mode="chat_completions",
    env_vars=("GOOGLE_API_KEY", "GEMINI_API_KEY"),
    base_url="https://generativelanguage.googleapis.com/v1beta", auth_type="api_key",
    default_aux_model="gemini-3.6-flash",
)

register_provider(gemini)
