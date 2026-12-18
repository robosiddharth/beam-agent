"""Mocked unit tests for the §8.4 provider picker and OAuth audit fixes."""

from __future__ import annotations

import importlib
import io
import json
from unittest.mock import MagicMock, patch

from beam_cli import models as models_mod
from beam_cli.models_catalog_static import _PROVIDER_MODELS
from providers import get_provider_profile


def _fake_http_response(payload: dict):
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode("utf-8")
    resp.__enter__ = lambda s: s
    resp.__exit__ = lambda s, *a: False
    return resp


def test_qwen_oauth_fallback_and_live_merge():
    assert "qwen3-coder-plus" in _PROVIDER_MODELS["qwen-oauth"]
    profile = get_provider_profile("qwen-oauth")
    assert profile is not None
    assert "qwen3-coder-plus" in profile.fallback_models
    assert profile.models_url == "https://portal.qwen.ai/v1/models"

    with patch("beam_cli.auth.resolve_qwen_runtime_credentials", return_value={"api_key": "tok", "base_url": "https://portal.qwen.ai/v1"}), \
         patch("beam_cli.models.fetch_api_models", return_value=["qwen3-coder-plus", "qwen3-max-live"]):
        got = models_mod._PROVIDER_CATALOG_FETCHERS["qwen-oauth"]("qwen-oauth", False)
    assert got == ["qwen3-coder-plus", "qwen3-coder", "qwen3-max-live"]


def test_minimax_global_and_cn_explicit_models_urls():
    mm = get_provider_profile("minimax")
    mm_cn = get_provider_profile("minimax-cn")
    mm_oauth = get_provider_profile("minimax-oauth")
    assert mm is not None and mm.models_url == "https://api.minimax.io/v1/models"
    assert mm_oauth is not None and mm_oauth.models_url == "https://api.minimax.io/v1/models"
    assert mm_cn is not None and mm_cn.models_url == "https://api.minimaxi.com/v1/models"


def test_gemini_fetch_models_uses_x_goog_api_key_header():
    gemini = get_provider_profile("gemini")
    assert gemini is not None
    captured_reqs = []

    def _fake_open(req, timeout=8.0):
        captured_reqs.append(req)
        return _fake_http_response({"models": [{"name": "models/gemini-2.5-pro"}, {"name": "models/gemini-2.5-flash"}]})

    with patch("beam_cli.urllib_security.open_credentialed_url", side_effect=_fake_open):
        got = gemini.fetch_models(api_key="AIzaTestKey123")

    assert got == ["gemini-2.5-pro", "gemini-2.5-flash"]
    headers = {k.lower(): v for k, v in captured_reqs[0].header_items()}
    assert headers.get("x-goog-api-key") == "AIzaTestKey123"
    assert "authorization" not in headers


def test_kilocode_explicit_models_url():
    kilo = get_provider_profile("kilocode")
    assert kilo is not None
    assert kilo.models_url == "https://api.kilo.ai/api/gateway/models"


def test_deepinfra_failure_returns_none_not_empty_list():
    with patch("beam_cli.models._fetch_deepinfra_models", return_value=[]):
        got = models_mod._PROVIDER_CATALOG_FETCHERS["deepinfra"]("deepinfra", False)
    assert got is None


def test_vertex_live_discovery_and_offline_fallback():
    vertex = get_provider_profile("vertex")
    assert vertex is not None
    assert vertex.supports_model_listing is True

    with patch("agent.vertex_adapter.get_vertex_credentials", return_value=("ya29.test", "proj-1")), \
         patch("agent.vertex_adapter._resolve_region", return_value="global"), \
         patch("beam_cli.urllib_security.open_credentialed_url",
               return_value=_fake_http_response({"publisherModels": [{"name": "publishers/google/models/gemini-2.5-pro"}]})):
        got = models_mod._PROVIDER_CATALOG_FETCHERS["vertex"]("vertex", False)
    assert "google/gemini-2.5-pro" in got

    with patch("agent.vertex_adapter.get_vertex_credentials", return_value=(None, None)):
        fallback = models_mod._PROVIDER_CATALOG_FETCHERS["vertex"]("vertex", False)
    assert fallback == _PROVIDER_MODELS["vertex"]


def test_ai_gateway_uses_api_key_credentials():
    with patch("beam_cli.models._api_key_credentials", return_value=("vck_test", "https://ai-gateway.vercel.sh/v1")), \
         patch("beam_cli.models._get_json", return_value={"data": [{"id": "openai/gpt-5", "type": "language", "tags": ["tool-use"]}]}) as mock_get:
        got = models_mod._fetch_ai_gateway_models()
    assert got == ["openai/gpt-5"]
    assert mock_get.call_args.kwargs["headers"]["Authorization"] == "Bearer vck_test"


def test_kimi_coding_device_code_oauth_and_refresh(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAM_HOME", str(tmp_path))
    monkeypatch.setenv("KIMI_CODING_OAUTH_CLIENT_ID", "test-kimi-client-id")
    oauth_mod = importlib.import_module("plugins.model-providers.kimi-coding.oauth")

    dc_resp = MagicMock(status_code=200)
    dc_resp.json.return_value = {
        "device_code": "dc_123",
        "user_code": "ABCD-1234",
        "verification_uri_complete": "https://auth.kimi.com/verify?code=ABCD-1234",
        "interval": 0.01,
        "expires_in": 60,
    }
    tok_resp = MagicMock(status_code=200)
    tok_resp.json.return_value = {
        "access_token": "kimi_acc_1",
        "refresh_token": "kimi_ref_1",
        "expires_in": 3600,
    }
    refresh_resp = MagicMock(status_code=200)
    refresh_resp.json.return_value = {
        "access_token": "kimi_acc_2",
        "refresh_token": "kimi_ref_2",
        "expires_in": 3600,
    }

    fake_client = MagicMock()
    fake_client.__enter__ = lambda s: s
    fake_client.__exit__ = lambda s, *a: False
    fake_client.post.side_effect = [dc_resp, tok_resp, refresh_resp]

    with patch("httpx.Client", return_value=fake_client):
        creds = oauth_mod.kimi_device_code_login(open_browser=False)
        assert creds["access_token"] == "kimi_acc_1"
        assert creds["base_url"] == "https://api.kimi.com/coding/v1"
        assert "X-Msh-Device-Id" in fake_client.post.call_args_list[0].kwargs["headers"]

        rotated = oauth_mod.refresh_kimi_credential(creds)
        assert rotated["access_token"] == "kimi_acc_2"
        assert rotated["refresh_token"] == "kimi_ref_2"
