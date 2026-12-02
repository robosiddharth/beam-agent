"""Model Context Protocol clients and OAuth.

``MCPServerTask`` is one connected MCP server: transport, schema cache, health
and lifecycle. OAuth is split by concern — ``mcp_oauth`` owns tokens and the
refresh fence, ``mcp_oauth_provider`` owns provider defaults and issuer
binding, and ``MCPOAuthManager`` coordinates the interactive flows.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    # Client
    "MCPServerTask": ("tools.mcp_tool", "MCPServerTask"),
    "sdk_httpx": ("tools.mcp_tool", "sdk_httpx"),
    # OAuth coordination
    "MCPOAuthManager": ("tools.mcp_oauth_manager", "MCPOAuthManager"),
    "BeamMCPOAuthProvider": ("tools.mcp_oauth_manager", "BeamMCPOAuthProvider"),
    "get_manager": ("tools.mcp_oauth_manager", "get_manager"),
    "reset_manager_for_tests": ("tools.mcp_oauth_manager", "reset_manager_for_tests"),
    # Tokens / refresh fence
    "BeamTokenStorage": ("tools.mcp_oauth", "BeamTokenStorage"),
    "build_oauth_auth": ("tools.mcp_oauth", "build_oauth_auth"),
    "remove_oauth_tokens": ("tools.mcp_oauth", "remove_oauth_tokens"),
    "force_interactive_oauth": ("tools.mcp_oauth", "force_interactive_oauth"),
    "suppress_interactive_oauth": ("tools.mcp_oauth", "suppress_interactive_oauth"),
    "OAuthNonInteractiveError": ("tools.mcp_oauth", "OAuthNonInteractiveError"),
    "RefreshFenceTimeout": ("tools.mcp_oauth", "RefreshFenceTimeout"),
    "acquire_refresh_fence": ("tools.mcp_oauth", "acquire_refresh_fence"),
    "release_refresh_fence": ("tools.mcp_oauth", "release_refresh_fence"),
    # Provider defaults / issuer binding
    "BeamProviderMixin": ("tools.mcp_oauth_provider", "BeamProviderMixin"),
    "build_provider_kwargs": ("tools.mcp_oauth_provider", "build_provider_kwargs"),
    "prepare_oauth_config": ("tools.mcp_oauth_provider", "prepare_oauth_config"),
    "bind_issuer_from_context": (
        "tools.mcp_oauth_provider",
        "bind_issuer_from_context",
    ),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
