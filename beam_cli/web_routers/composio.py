"""Composio REST API routes for Beam.

Provides endpoints for the frontend desktop app to:
- Check Composio auth status
- Start and poll browser login sessions
- Live-browse 250+ integrations catalog
- List active connected accounts
- Initiate OAuth connection flows
- Disconnect accounts
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query

from pydantic import BaseModel

from beam_cli.web_routers._common import _config_profile_scope, destructive_profile

router = APIRouter(prefix="/api/composio", tags=["composio"])


def _get_service():
    from beam_services.composio_service import ComposioService

    return ComposioService.get_instance()


class SetKeyPayload(BaseModel):
    api_key: str
    org_id: Optional[str] = None


class ConnectPayload(BaseModel):
    toolkit: str
    user_id: Optional[str] = None


@router.get("/status")
def get_composio_status(profile: Optional[str] = None):
    """Returns the current Composio authentication status."""
    with _config_profile_scope(profile):
        service = _get_service()
        return service.get_status()


@router.post("/login/session")
def create_login_session(scope: str = "user", profile: Optional[str] = None):
    """Initiates a CLI browser login session."""
    profile = destructive_profile(profile, "POST /api/composio/login/session")
    with _config_profile_scope(profile):
        service = _get_service()
        res = service.create_auth_session(scope=scope)
    if not res.get("success"):
        raise HTTPException(status_code=500, detail=res.get("error", "Failed to initiate login"))
    return res


@router.get("/login/poll")
def poll_login_session(
    session_id: str = Query(..., description="The session ID from create_login_session"),
    profile: Optional[str] = None,
):
    """Polls for login completion."""
    profile = destructive_profile(profile, "GET /api/composio/login/poll")
    with _config_profile_scope(profile):
        service = _get_service()
        try:
            return service.poll_auth_session(session_id)
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Failed to persist Composio credentials: {exc}")


@router.post("/key")
def set_composio_key(payload: SetKeyPayload, profile: Optional[str] = None):
    """Manually saves a Composio API key."""
    if not payload.api_key or not payload.api_key.strip():
        raise HTTPException(status_code=400, detail="API key is required")
    profile = destructive_profile(profile, "POST /api/composio/key")
    with _config_profile_scope(profile):
        service = _get_service()
        try:
            service.set_api_key(payload.api_key, payload.org_id)
        except (OSError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=500, detail=f"Failed to save API key: {exc}")
    return {"success": True, "message": "API key saved"}


@router.get("/toolkits")
def list_toolkits(category: Optional[str] = None, refresh: bool = False, profile: Optional[str] = None):
    """Lists available toolkits / apps with connection metadata."""
    with _config_profile_scope(profile):
        service = _get_service()
        items = service.list_toolkits(category=category, force_refresh=refresh)
        accounts = service.list_connected_accounts()
    connected_slugs = {a.get("toolkit_slug", "").lower() for a in accounts}

    # Annotate with connected state
    for item in items:
        item["connected"] = item["slug"].lower() in connected_slugs

    return {"toolkits": items, "count": len(items)}


@router.get("/accounts")
def list_connected_accounts(profile: Optional[str] = None):
    """Lists all active connected accounts."""
    with _config_profile_scope(profile):
        service = _get_service()
        accounts = service.list_connected_accounts()
    return {"accounts": accounts, "count": len(accounts)}


@router.post("/connect")
def connect_toolkit(payload: ConnectPayload, profile: Optional[str] = None):
    """Initiates OAuth authorization for an app."""
    if not payload.toolkit:
        raise HTTPException(status_code=400, detail="Toolkit is required")
    profile = destructive_profile(profile, "POST /api/composio/connect")
    with _config_profile_scope(profile):
        service = _get_service()
        try:
            res = service.initiate_connection(payload.toolkit, user_id=payload.user_id)
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Failed to persist Composio config: {exc}")
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed to initiate connection"))
    return res


@router.delete("/accounts/{connection_id}")
def disconnect_account(connection_id: str, profile: Optional[str] = None):
    """Disconnects an active account."""
    profile = destructive_profile(profile, "DELETE /api/composio/accounts/{connection_id}")
    with _config_profile_scope(profile):
        service = _get_service()
        res = service.disconnect_account(connection_id)
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed to disconnect account"))
    return {"success": True}


class ExecuteToolPayload(BaseModel):
    tool_slug: str
    arguments: dict[str, Any] = {}
    connected_account_id: Optional[str] = None
    user_id: Optional[str] = None


class GenerateMcpPayload(BaseModel):
    toolkits: Optional[list[str]] = None


@router.post("/tools/execute")
def execute_tool(payload: ExecuteToolPayload, profile: Optional[str] = None):
    """Executes a Composio tool action directly."""
    profile = destructive_profile(profile, "POST /api/composio/tools/execute")
    with _config_profile_scope(profile):
        service = _get_service()
        try:
            res = service.execute_tool(
                tool_slug=payload.tool_slug,
                arguments=payload.arguments,
                connected_account_id=payload.connected_account_id,
                user_id=payload.user_id,
            )
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Failed to persist Composio config: {exc}")
    if not res.get("success"):
        raise HTTPException(
            status_code=res.get("status_code", 400),
            detail=res.get("error", "Tool execution failed"),
        )
    return res


@router.get("/tools/{tool_slug}")
def get_tool_info(tool_slug: str, profile: Optional[str] = None):
    """Retrieves schema and parameter documentation for a specific tool."""
    with _config_profile_scope(profile):
        service = _get_service()
        res = service.get_tool_info(tool_slug)
    if not res.get("success"):
        raise HTTPException(
            status_code=res.get("status_code", 404),
            detail=res.get("error", f"Tool {tool_slug} not found or inaccessible"),
        )
    return res


@router.get("/toolkits/{toolkit_slug}/tools")
def list_toolkit_tools(toolkit_slug: str, profile: Optional[str] = None):
    """Lists all available actions and tools for a specific toolkit."""
    with _config_profile_scope(profile):
        service = _get_service()
        tools = service.list_toolkit_tools(toolkit_slug)
    return {"toolkit": toolkit_slug, "tools": tools, "count": len(tools)}


@router.post("/mcp/generate")
def generate_mcp_url(payload: GenerateMcpPayload, profile: Optional[str] = None):
    """Generates a dynamic MCP server endpoint for specified toolkits."""
    profile = destructive_profile(profile, "POST /api/composio/mcp/generate")
    with _config_profile_scope(profile):
        service = _get_service()
        res = service.generate_mcp_url(toolkits=payload.toolkits)
    if not res.get("success"):
        raise HTTPException(
            status_code=res.get("status_code", 400),
            detail=res.get("error", "Failed to generate MCP URL"),
        )
    return res
