"""Beam Dashboard Auth Provider (Beam Portal OAuth + PKCE)."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import urllib.parse
from typing import Any, Optional

import plugins.dashboard_auth._shared as shared
from beam_cli.dashboard_auth import (
    InvalidCodeError,
    LoginStart,
    ProviderError,
    RefreshExpiredError,
    Session,
)

logger = logging.getLogger(__name__)
_TAG = "dashboard-auth-beam"
DEFAULT_PORTAL_URL = "https://inference-api.beam.eco/v1"
LAST_SKIP_REASON: str = ""


class NousDashboardAuthProvider(shared.JwtOAuthProvider):
    name = "beam"
    display_name = "Beam Portal"

    def __init__(
        self,
        *,
        client_id: str,
        portal_url: str = DEFAULT_PORTAL_URL,
        token_leeway: float = shared.DEFAULT_TOKEN_LEEWAY_SECONDS,
        **kwargs: Any,
    ) -> None:
        if not client_id or not client_id.startswith("agent:"):
            raise ValueError(f"client_id must start with 'agent:', got {client_id!r}")
        self._client_id = client_id
        self._portal_url = portal_url if portal_url else DEFAULT_PORTAL_URL
        self._token_leeway = shared.parse_leeway(token_leeway)
        self._jwks_client: Any = None

    def _jwks_uri(self) -> str:
        return f"{self._portal_url}/.well-known/jwks.json"

    def start_login(self, *, redirect_uri: str) -> LoginStart:
        state = secrets.token_urlsafe(32)
        code_verifier = secrets.token_urlsafe(64)
        digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
        code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")

        params = {
            "response_type": "code",
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "scope": "agent_dashboard:access",
            "code_challenge_method": "S256",
            "state": state,
            "code_challenge": code_challenge,
        }
        redirect_url = f"{self._portal_url}/oauth/authorize?{urllib.parse.urlencode(params)}"
        cookie_payload = {
            "beam_session_pkce": f"state={state};verifier={code_verifier}"
        }
        return LoginStart(redirect_url=redirect_url, cookie_payload=cookie_payload)

    def complete_login(
        self, *, code: str, state: str, code_verifier: str, redirect_uri: str
    ) -> Session:
        token_url = f"{self._portal_url}/oauth/token"
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": self._client_id,
            "code_verifier": code_verifier,
        }
        try:
            resp = shared.httpx.post(
                token_url,
                data=data,
                headers=shared.JSON_HEADERS,
                timeout=shared.TOKEN_ENDPOINT_TIMEOUT_SEC,
            )
        except Exception as exc:
            raise ProviderError(f"portal unreachable during complete_login: {exc}") from exc

        if resp.status_code == 400:
            err_msg = "bad_request"
            try:
                body = resp.json()
                if isinstance(body, dict):
                    err_msg = body.get("error", "bad_request")
                else:
                    err_msg = resp.text
            except Exception:
                err_msg = resp.text
            raise InvalidCodeError(f"invalid_grant: {err_msg}")
        elif resp.status_code != 200:
            raise ProviderError(f"portal token endpoint returned {resp.status_code}: {resp.text}")

        try:
            body = resp.json()
        except Exception as exc:
            raise ProviderError(f"portal returned non-JSON body: {exc}") from exc

        if not isinstance(body, dict):
            raise ProviderError("portal returned unexpected non-dict body")

        token_type = body.get("token_type", "")
        if token_type.lower() != "bearer":
            raise ProviderError(f"unexpected token_type: {token_type!r}")

        access_token = body.get("access_token")
        if not access_token:
            raise ProviderError("missing access_token in token response")

        refresh_token = body.get("refresh_token", "")
        claims = self._claims_for(access_token)
        return self._session(access_token, refresh_token, claims)

    def refresh_session(self, *, refresh_token: str) -> Session:
        if not refresh_token:
            raise RefreshExpiredError("no refresh token present in session")

        token_url = f"{self._portal_url}/oauth/token"
        data = {
            "grant_type": "refresh_token",
            "client_id": self._client_id,
            "refresh_token": refresh_token,
        }
        headers = {
            **shared.JSON_HEADERS,
            "x-beam-refresh-token": refresh_token,
        }
        try:
            resp = shared.httpx.post(
                token_url,
                data=data,
                headers=headers,
                timeout=shared.TOKEN_ENDPOINT_TIMEOUT_SEC,
            )
        except Exception as exc:
            raise ProviderError(f"portal unreachable during refresh_session: {exc}") from exc

        if resp.status_code == 400:
            raise RefreshExpiredError(f"refresh token expired or invalid: {resp.text}")
        elif resp.status_code != 200:
            raise ProviderError(f"portal refresh returned {resp.status_code}: {resp.text}")

        try:
            body = resp.json()
        except Exception as exc:
            raise ProviderError(f"portal returned non-JSON body: {exc}") from exc

        access_token = body.get("access_token")
        if not access_token:
            raise ProviderError("missing access_token in refresh response")

        new_refresh = body.get("refresh_token", refresh_token)
        claims = self._claims_for(access_token)
        return self._session(access_token, new_refresh, claims)

    def revoke_session(self, *, refresh_token: str) -> None:
        pass

    def verify_session(self, *, access_token: str) -> Optional[Session]:
        if not access_token or access_token.count(".") != 2:
            return None
        try:
            claims = self._claims_for(access_token)
        except InvalidCodeError:
            return None
        return self._session(access_token, "", claims)

    def _claims_for(self, token: str) -> dict[str, Any]:
        claims = shared.verify_jwt(
            token,
            self._get_jwks_client(),
            algorithms=["RS256"],
            audience=self._client_id,
            issuer=self._portal_url,
            label="access token",
            leeway=self._token_leeway,
        )
        instance_id = self._client_id.removeprefix("agent:")
        token_inst = claims.get("agent_instance_id")
        if token_inst is not None and token_inst != instance_id:
            raise ProviderError(
                f"agent_instance_id mismatch: token={token_inst!r} != client={instance_id!r}"
            )
        if "oauth_contract_version" not in claims:
            logger.warning("token missing oauth_contract_version")
        return claims

    def _session(self, access_token: str, refresh_token: str, claims: dict[str, Any]) -> Session:
        user_id = str(claims.get("sub", ""))
        if not user_id:
            raise ProviderError("access token missing 'sub' claim")
        return Session(
            user_id=user_id,
            email="",
            display_name="",
            org_id=str(claims.get("org_id", "")),
            provider=self.name,
            expires_at=int(claims["exp"]),
            access_token=access_token,
            refresh_token=refresh_token,
        )


def register(ctx: Any) -> None:
    global LAST_SKIP_REASON
    cfg = shared.load_config_section(logger, _TAG, "dashboard", "oauth")
    client_id = shared.resolve_env_or_cfg("BEAM_DASHBOARD_OAUTH_CLIENT_ID", cfg.get("client_id"))
    portal_url = shared.resolve_env_or_cfg("BEAM_DASHBOARD_PORTAL_URL", cfg.get("portal_url")) or DEFAULT_PORTAL_URL
    raw_leeway = cfg.get("token_leeway", shared.DEFAULT_TOKEN_LEEWAY_SECONDS)
    leeway = shared.parse_leeway(raw_leeway)

    if not client_id:
        LAST_SKIP_REASON = "BEAM_DASHBOARD_OAUTH_CLIENT_ID is not configured"
        return

    LAST_SKIP_REASON = ""
    provider = NousDashboardAuthProvider(
        client_id=client_id,
        portal_url=portal_url,
        token_leeway=leeway,
    )
    ctx.register_dashboard_auth_provider(provider)
