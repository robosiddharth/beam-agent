"""Composio tools for the Beam Agent.

Enables the Beam agent to:
- Discover connected external apps (Slack, GitHub, Gmail, Linear, Jira, Discord, etc.)
- Execute actions across connected apps using Composio tool router
- Provide connection links if an app needs authorization
"""

import json
import logging
from typing import Any, Dict, Optional

from beam_services.composio_service import ComposioService
from tools.registry import registry, tool_error

logger = logging.getLogger("beam.tools.composio")


def check_composio_requirements() -> bool:
    """Return True only when Composio API key is configured for the active profile."""
    try:
        return ComposioService.get_instance().is_authenticated()
    except (RuntimeError, OSError, ValueError):
        return False


def composio_apps_tool(category: Optional[str] = None) -> str:
    """Lists connected and available apps via Composio."""
    service = ComposioService.get_instance()
    if not service.is_authenticated():
        return json.dumps({
            "status": "unauthenticated",
            "message": "Composio is not connected yet. Configure COMPOSIO_API_KEY or connect via the Customizations > Apps tab."
        }, indent=2)

    accounts = service.list_connected_accounts()
    toolkits = service.list_toolkits(category=category)
    connected_slugs = {a.get("toolkit_slug", "").lower() for a in accounts}

    return json.dumps({
        "status": "active",
        "connected_apps": [
            {
                "name": a.get("toolkit_name"),
                "slug": a.get("toolkit_slug"),
                "account_name": a.get("account_name"),
                "status": a.get("status")
            }
            for a in accounts
        ],
        "available_apps_sample": [
            {"name": t.get("name"), "slug": t.get("slug"), "category": t.get("category")}
            for t in toolkits[:15] if t.get("slug") not in connected_slugs
        ]
    }, indent=2)


def composio_connect_tool(app: str) -> str:
    """Returns an OAuth connection link for the user to authorize an app."""
    if not app:
        return tool_error("app parameter is required (e.g. slack, github, gmail)")

    service = ComposioService.get_instance()
    res = service.initiate_connection(app.strip().lower())
    if not res.get("success"):
        return tool_error(f"Failed to initiate connection for {app}: {res.get('error')}")

    return json.dumps({
        "status": "initiated",
        "app": app,
        "authorization_url": res.get("redirect_url"),
        "message": f"Please authorize {app.capitalize()} using the link: {res.get('redirect_url')}"
    }, indent=2)


def composio_execute_tool(app: str, action: str, params: Optional[Any] = None) -> str:
    """Executes an action in a connected Composio app."""
    if not app or not action:
        return tool_error("Both 'app' and 'action' parameters are required.")

    service = ComposioService.get_instance()
    if not service.is_authenticated():
        return tool_error("Composio is not authenticated. Connect Composio in Customizations > Apps first.")

    # Parameter coercion
    exec_params = {}
    if isinstance(params, str):
        try:
            parsed = json.loads(params)
            if isinstance(parsed, dict):
                exec_params = parsed
        except Exception:
            exec_params = {}
    elif isinstance(params, dict):
        exec_params = params

    # Normalize action slug
    action_slug = action.strip().upper()
    app_prefix = app.strip().upper() + "_"
    if not action_slug.startswith(app_prefix) and not "_" in action_slug:
        action_slug = f"{app_prefix}{action_slug}"

    # 1. Primary: Direct Composio v3.1 REST API execution
    res = service.execute_tool(tool_slug=action_slug, arguments=exec_params)
    if res.get("success"):
        return json.dumps({"success": True, "result": res.get("data")}, default=str, indent=2)

    # If action failed because account needs authorization or is expired, provide 1-click connect URL
    err_str = str(res.get("error", "")).lower()
    if any(k in err_str for k in ("no connected account", "expired", "unauthorized", "auth", "not connected")):
        conn_res = service.initiate_connection(app.strip().lower())
        auth_url = conn_res.get("redirect_url")
        if auth_url:
            return json.dumps({
                "success": False,
                "error": f"Authorization required for {app}. Please authorize using the link below.",
                "authorization_url": auth_url,
                "needs_auth": True
            }, indent=2)

    # 2. Fallback: Composio Python SDK if available
    try:
        from composio import Composio
        c = Composio(api_key=service.get_api_key())
        sdk_res = c.tools.execute(
            action_name=action_slug,
            params=exec_params,
            user_id="default"
        )
        return json.dumps({"success": True, "result": sdk_res}, default=str, indent=2)
    except Exception as exc:
        logger.error(f"Composio execution error: {exc}")
        err_msg = res.get("error") or str(exc)
        return tool_error(f"Composio action {action} failed: {err_msg}")


def composio_tool_info_tool(tool_slug: str) -> str:
    """Retrieves schema and parameter requirements for a Composio tool action."""
    if not tool_slug:
        return tool_error("tool_slug parameter is required (e.g. 'GMAIL_SEND_EMAIL', 'SLACK_POST_MESSAGE')")

    service = ComposioService.get_instance()
    res = service.get_tool_info(tool_slug)
    if not res.get("success"):
        return tool_error(f"Could not retrieve tool info for {tool_slug}: {res.get('error')}")

    return json.dumps(res.get("tool"), default=str, indent=2)


COMPOSIO_APPS_SCHEMA = {
    "name": "composio_apps",
    "description": "List external apps connected via Composio (Slack, GitHub, Gmail, Linear, Jira, Discord, Notion, etc.) and check available integrations.",
    "parameters": {
        "type": "object",
        "properties": {
            "category": {
                "type": "string",
                "description": "Optional category filter (e.g. Communication, Productivity, Developer Tools, CRM & Sales)"
            }
        },
        "required": []
    }
}

COMPOSIO_CONNECT_SCHEMA = {
    "name": "composio_connect",
    "description": "Generate a 1-click authorization link to connect an external app (Slack, GitHub, Gmail, Jira, Notion, etc.) for the user.",
    "parameters": {
        "type": "object",
        "properties": {
            "app": {
                "type": "string",
                "description": "App slug to connect (e.g. 'slack', 'github', 'gmail', 'linear', 'jira', 'notion')"
            }
        },
        "required": ["app"]
    }
}

COMPOSIO_EXECUTE_SCHEMA = {
    "name": "composio_execute",
    "description": "Execute an action in any connected external app (e.g. send a Slack message, create a GitHub issue, send an email, search Notion pages).",
    "parameters": {
        "type": "object",
        "properties": {
            "app": {
                "type": "string",
                "description": "App slug (e.g. 'slack', 'github', 'gmail')"
            },
            "action": {
                "type": "string",
                "description": "Specific action to perform in that app (e.g. 'slack_send_message', 'github_create_issue')"
            },
            "params": {
                "type": "object",
                "description": "Parameters for the action."
            }
        },
        "required": ["app", "action"]
    }
}

# Register tools with Beam central registry
registry.register(
    name="composio_apps",
    toolset="apps",
    schema=COMPOSIO_APPS_SCHEMA,
    handler=lambda args, **kw: composio_apps_tool(category=args.get("category")),
    check_fn=check_composio_requirements,
    emoji="🔌"
)

registry.register(
    name="composio_connect",
    toolset="apps",
    schema=COMPOSIO_CONNECT_SCHEMA,
    handler=lambda args, **kw: composio_connect_tool(app=args.get("app")),
    check_fn=check_composio_requirements,
    emoji="🔗"
)

registry.register(
    name="composio_execute",
    toolset="apps",
    schema=COMPOSIO_EXECUTE_SCHEMA,
    handler=lambda args, **kw: composio_execute_tool(
        app=args.get("app"),
        action=args.get("action"),
        params=args.get("params")
    ),
    check_fn=check_composio_requirements,
    emoji="⚡"
)

COMPOSIO_TOOL_INFO_SCHEMA = {
    "name": "composio_tool_info",
    "description": "Inspect parameter requirements and schema for a specific Composio action (e.g. 'GMAIL_SEND_EMAIL', 'SLACK_POST_MESSAGE', 'GITHUB_CREATE_ISSUE') before executing it.",
    "parameters": {
        "type": "object",
        "properties": {
            "tool_slug": {
                "type": "string",
                "description": "The exact action slug to inspect (e.g. 'GMAIL_SEND_EMAIL', 'SLACK_POST_MESSAGE')"
            }
        },
        "required": ["tool_slug"]
    }
}

registry.register(
    name="composio_tool_info",
    toolset="apps",
    schema=COMPOSIO_TOOL_INFO_SCHEMA,
    handler=lambda args, **kw: composio_tool_info_tool(tool_slug=args.get("tool_slug")),
    check_fn=check_composio_requirements,
    emoji="🔍"
)
