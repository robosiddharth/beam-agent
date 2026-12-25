"""Production-grade Composio service for Beam.

Manages Composio authentication, app/toolkit directory, OAuth connection flows,
connected accounts, and tool execution for the Beam Agent and Desktop UI.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from beam_constants import get_beam_home

logger = logging.getLogger("beam.services.composio")

# API Endpoints
COMPOSIO_BACKEND_URL = os.environ.get("COMPOSIO_BACKEND_URL", "https://backend.composio.dev")
COMPOSIO_DASHBOARD_URL = os.environ.get("COMPOSIO_DASHBOARD_URL", "https://dashboard.composio.dev")

# In-memory cache for catalog
_CATALOG_CACHE: dict[str, Any] = {"timestamp": 0.0, "data": []}
_CATALOG_CACHE_TTL = 3600.0  # 1 hour

# Curated catalog of top integrations with rich metadata for immediate offline/display readiness
BUILTIN_TOOLKITS = [
    {
        "slug": "slack",
        "name": "Slack",
        "description": "Send messages, monitor channels, manage threads, and automate workflows in your Slack workspace.",
        "category": "Communication",
        "icon": "slack",
        "popular": True,
    },
    {
        "slug": "github",
        "name": "GitHub",
        "description": "Manage repositories, pull requests, issues, discussions, and commit code directly.",
        "category": "Developer Tools",
        "icon": "github",
        "popular": True,
    },
    {
        "slug": "gmail",
        "name": "Gmail",
        "description": "Read, draft, send emails, organize labels, and search messages across your Google account.",
        "category": "Productivity",
        "icon": "mail",
        "popular": True,
    },
    {
        "slug": "googlecalendar",
        "name": "Google Calendar",
        "description": "Create, schedule, reschedule, and retrieve events and check availability on your calendar.",
        "category": "Productivity",
        "icon": "calendar",
        "popular": True,
    },
    {
        "slug": "googledrive",
        "name": "Google Drive",
        "description": "Upload, search, read, download, and manage documents, spreadsheets, and files in Drive.",
        "category": "Productivity",
        "icon": "folder",
        "popular": True,
    },
    {
        "slug": "linear",
        "name": "Linear",
        "description": "Track issues, sprint cycles, projects, and roadmaps with high-velocity issue tracking.",
        "category": "Developer Tools",
        "icon": "layers",
        "popular": True,
    },
    {
        "slug": "notion",
        "name": "Notion",
        "description": "Read and query databases, create pages, update documentation, and manage knowledge bases.",
        "category": "Productivity",
        "icon": "book-open",
        "popular": True,
    },
    {
        "slug": "jira",
        "name": "Jira",
        "description": "Create and manage sprints, agile boards, tickets, components, and project tracking.",
        "category": "Developer Tools",
        "icon": "check-square",
        "popular": True,
    },
    {
        "slug": "discord",
        "name": "Discord",
        "description": "Interact with Discord servers, post announcements, read channels, and manage webhooks.",
        "category": "Communication",
        "icon": "message-circle",
        "popular": True,
    },
    {
        "slug": "hubspot",
        "name": "HubSpot",
        "description": "Manage CRM contacts, companies, deals, tickets, and automated customer marketing pipelines.",
        "category": "CRM & Sales",
        "icon": "users",
        "popular": True,
    },
    {
        "slug": "salesforce",
        "name": "Salesforce",
        "description": "Query leads, opportunities, enterprise accounts, contacts, and custom CRM objects.",
        "category": "CRM & Sales",
        "icon": "cloud",
        "popular": True,
    },
    {
        "slug": "zendesk",
        "name": "Zendesk",
        "description": "Manage customer support tickets, satisfaction ratings, organizations, and user profiles.",
        "category": "CRM & Sales",
        "icon": "headphones",
        "popular": True,
    },
    {
        "slug": "stripe",
        "name": "Stripe",
        "description": "Inspect customer payments, subscriptions, invoices, charges, and dispute records.",
        "category": "Finance & Data",
        "icon": "credit-card",
        "popular": True,
    },
    {
        "slug": "trello",
        "name": "Trello",
        "description": "Organize boards, lists, and cards, assign members, and track kanban task stages.",
        "category": "Productivity",
        "icon": "trello",
        "popular": True,
    },
    {
        "slug": "asana",
        "name": "Asana",
        "description": "Coordinate work, tasks, projects, portfolios, and team assignments effortlessly.",
        "category": "Productivity",
        "icon": "check-circle",
        "popular": True,
    },
    {
        "slug": "zoom",
        "name": "Zoom",
        "description": "Schedule video meetings, retrieve recordings, inspect attendees, and manage webinars.",
        "category": "Communication",
        "icon": "video",
        "popular": True,
    },
    {
        "slug": "gitlab",
        "name": "GitLab",
        "description": "Manage GitLab repositories, merge requests, CI/CD pipelines, and project issues.",
        "category": "Developer Tools",
        "icon": "git-pull-request",
        "popular": False,
    },
    {
        "slug": "airtable",
        "name": "Airtable",
        "description": "Read, query, create, and update records, views, and bases with relational spreadsheet power.",
        "category": "Productivity",
        "icon": "database",
        "popular": False,
    },
    {
        "slug": "whatsapp",
        "name": "WhatsApp",
        "description": "Send notifications, messages, media, and templates through WhatsApp Business.",
        "category": "Communication",
        "icon": "phone",
        "popular": False,
    },
    {
        "slug": "telegram",
        "name": "Telegram",
        "description": "Send and receive messages, media, and polls through Telegram bot integrations.",
        "category": "Communication",
        "icon": "send",
        "popular": False,
    },
    {
        "slug": "sentry",
        "name": "Sentry",
        "description": "Track application crashes, error issues, performance traces, and release alerts.",
        "category": "Developer Tools",
        "icon": "alert-triangle",
        "popular": False,
    },
    {
        "slug": "intercom",
        "name": "Intercom",
        "description": "Manage user conversations, customer help center articles, and customer messaging.",
        "category": "CRM & Sales",
        "icon": "message-square",
        "popular": False,
    },
    {
        "slug": "quickbooks",
        "name": "QuickBooks",
        "description": "Manage accounting ledgers, invoices, customers, vendors, and business payments.",
        "category": "Finance & Data",
        "icon": "file-text",
        "popular": False,
    },
    {
        "slug": "snowflake",
        "name": "Snowflake",
        "description": "Execute warehouse queries, query schemas, and analyze data pipelines.",
        "category": "Finance & Data",
        "icon": "database",
        "popular": False,
    },
]


class ComposioService:
    """Singleton service for managing Composio integrations in Beam."""

    _instance: Optional[ComposioService] = None

    @classmethod
    def get_instance(cls) -> ComposioService:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self) -> None:
        self._api_keys: dict[str, Optional[str]] = {}

    @property
    def _api_key(self) -> Optional[str]:
        return self._api_keys.get(self._profile_key())

    @_api_key.setter
    def _api_key(self, value: Optional[str]) -> None:
        self._api_keys[self._profile_key()] = value

    @staticmethod
    def _profile_key() -> str:
        return str(get_beam_home().resolve())

    @staticmethod
    def _config_path() -> Path:
        return get_beam_home() / "composio.json"

    def _read_config_data(self) -> dict[str, Any]:
        path = self._config_path()
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.debug(f"Failed reading {path}: {exc}")
            return {}

    def _write_config_data(self, data: dict[str, Any]) -> None:
        path = self._config_path()
        tmp_path: Optional[str] = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
            try:
                if os.name != "nt":
                    os.chmod(tmp_path, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    fd = -1
                    json.dump(data, handle, indent=2)
                    handle.flush()
                    os.fsync(handle.fileno())
            finally:
                if fd >= 0:
                    os.close(fd)
            os.replace(tmp_path, path)
            tmp_path = None
        except (OSError, TypeError, ValueError):
            logger.warning(f"Could not write {path}", exc_info=True)
            raise
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    def get_user_id(self) -> str:
        """Returns the persisted Composio user_id for the active Beam profile."""
        data = self._read_config_data()
        uid = data.get("user_id")
        if isinstance(uid, str) and uid.strip():
            return uid.strip()
        uid = f"beam-{uuid.uuid4().hex}"
        data["user_id"] = uid
        self._write_config_data(data)
        return uid

    def _resolve_user_id(self, user_id: Optional[str]) -> str:
        if not user_id or user_id == "default":
            return self.get_user_id()
        return user_id

    def _load_stored_key(self) -> Optional[str]:
        """Loads API key from secret scope / env or profile composio.json."""
        from agent.secret_scope import get_secret

        if scoped_key := get_secret("COMPOSIO_API_KEY"):
            key = scoped_key.strip()
            self._api_key = key
            return key

        data = self._read_config_data()
        if key := data.get("api_key"):
            if isinstance(key, str) and key.strip():
                stripped = key.strip()
                self._api_key = stripped
                return stripped

        self._api_key = None
        return None

    def get_api_key(self, force_reload: bool = False) -> Optional[str]:
        return self._load_stored_key()

    def set_api_key(self, api_key: str, org_id: Optional[str] = None) -> None:
        """Saves and activates a Composio API key for the active profile."""
        stripped = api_key.strip()
        data = self._read_config_data()
        data["api_key"] = stripped
        data["updated_at"] = time.time()
        if org_id:
            data["org_id"] = org_id
        self._write_config_data(data)
        self._api_key = stripped

    def is_authenticated(self) -> bool:
        return bool(self.get_api_key())

    def create_auth_session(self, scope: str = "user") -> dict[str, Any]:
        """Initiates a CLI browser login session with Composio."""
        url = f"{COMPOSIO_BACKEND_URL}/api/v3.1/cli/create-session"
        try:
            resp = requests.post(url, json={"scope": scope}, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            session_id = data.get("id")
            return {
                "success": True,
                "session_id": session_id,
                "code": data.get("code"),
                "login_url": f"{COMPOSIO_DASHBOARD_URL}/?cliKey={session_id}",
                "expires_at": data.get("expiresAt"),
            }
        except Exception as exc:
            logger.error(f"Error creating auth session: {exc}")
            return {"success": False, "error": str(exc)}

    def poll_auth_session(self, session_id: str) -> dict[str, Any]:
        """Polls the status of an ongoing CLI login session."""
        url = f"{COMPOSIO_BACKEND_URL}/api/v3.1/cli/get-session"
        try:
            resp = requests.get(url, params={"id": session_id}, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            status = str(data.get("status") or "").lower()
            api_key = (
                data.get("api_key")
                or data.get("apiKey")
                or (data.get("account") or {}).get("api_key")
                or (data.get("account") or {}).get("apiKey")
                or data.get("key")
                or data.get("token")
            )

            # Composio marks completed browser CLI login sessions as status == 'linked' (or 'completed'/'active')
            if (status in ("completed", "linked", "active", "success") or api_key) and api_key:
                org_id = None
                account = data.get("account")
                if isinstance(account, dict):
                    org_id = account.get("org_id") or account.get("orgId")
                self.set_api_key(api_key, org_id)
                return {
                    "completed": True,
                    "status": "completed",
                    "api_key": api_key,
                    "account": account,
                }

            # Check if user data file was updated on disk by browser or cli
            self._load_stored_key()
            if self.is_authenticated():
                verify = self.get_status()
                if verify.get("authenticated"):
                    return {
                        "completed": True,
                        "status": "completed",
                        "api_key": self.get_api_key(),
                        "account": None,
                    }

            return {
                "completed": False,
                "status": status or "pending",
            }
        except Exception as exc:
            logger.error(f"Error polling auth session {session_id}: {exc}")
            # If the session network check failed, check if stored credentials are authenticated
            self._load_stored_key()
            if self.is_authenticated():
                verify = self.get_status()
                if verify.get("authenticated"):
                    return {
                        "completed": True,
                        "status": "completed",
                        "api_key": self.get_api_key(),
                    }
            return {"completed": False, "status": "error", "error": str(exc)}

    def _get_auth_headers(self) -> dict[str, str]:
        """Returns the appropriate header based on whether the key is a user or project key."""
        key = self.get_api_key()
        if not key:
            return {}
        header_name = "x-user-api-key" if key.startswith("uak_") else "x-api-key"
        return {header_name: key}

    def get_status(self) -> dict[str, Any]:
        """Returns the current connection state and account information."""
        key = self.get_api_key(force_reload=True)
        if not key:
            return {"authenticated": False, "status": "unauthenticated"}

        # Attempt to ping connected_accounts or toolkits to verify validity
        try:
            headers = self._get_auth_headers()
            resp = requests.get(
                f"{COMPOSIO_BACKEND_URL}/api/v3.1/connected_accounts",
                headers=headers,
                params={"limit": 1},
                timeout=10,
            )
            if resp.status_code == 200:
                return {
                    "authenticated": True,
                    "status": "active",
                    "api_key_masked": f"{key[:8]}...{key[-4:]}" if len(key) > 12 else "***",
                }
            elif resp.status_code == 401:
                return {"authenticated": False, "status": "invalid_key", "error": "API key expired or invalid"}
        except Exception as exc:
            logger.debug(f"Status check exception: {exc}")

        return {
            "authenticated": True,
            "status": "unverified",
            "api_key_masked": f"{key[:8]}...{key[-4:]}" if len(key) > 12 else "***",
        }

    def list_toolkits(self, category: Optional[str] = None, force_refresh: bool = False) -> list[dict[str, Any]]:
        """Lists available toolkits from Composio live API, falling back gracefully to curated catalog."""
        global _CATALOG_CACHE
        now = time.time()

        # Check in-memory cache
        if not force_refresh and _CATALOG_CACHE["data"] and (now - _CATALOG_CACHE["timestamp"] < _CATALOG_CACHE_TTL):
            items = _CATALOG_CACHE["data"]
            if category and category.lower() != "all":
                return [i for i in items if i.get("category", "").lower() == category.lower()]
            return items

        key = self.get_api_key()
        live_items = []
        if key:
            try:
                headers = self._get_auth_headers()
                resp = requests.get(
                    f"{COMPOSIO_BACKEND_URL}/api/v3.1/toolkits",
                    headers=headers,
                    params={"limit": 250},
                    timeout=15,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    raw_items = data.get("items") or data.get("data") or []
                    for item in raw_items:
                        slug = item.get("slug") or item.get("name")
                        if not slug:
                            continue
                        cat = item.get("category") or "Other"
                        if isinstance(cat, dict):
                            cat = cat.get("name", "Other")
                        live_items.append({
                            "slug": slug.lower(),
                            "name": item.get("name") or slug.capitalize(),
                            "description": item.get("description") or f"Integrate {slug.capitalize()} tools with your Beam agent.",
                            "category": cat,
                            "icon": item.get("icon") or slug.lower(),
                            "logo_url": item.get("logo") or item.get("avatar"),
                            "popular": False,
                        })
            except Exception as exc:
                logger.warning(f"Could not live-fetch Composio toolkits: {exc}")

        # Merge with curated catalog so icons, popularity, and categories are polished
        merged_by_slug: dict[str, dict[str, Any]] = {}
        for b in BUILTIN_TOOLKITS:
            merged_by_slug[b["slug"]] = dict(b)

        for l in live_items:
            slug = l["slug"]
            if slug in merged_by_slug:
                merged_by_slug[slug]["description"] = l["description"] or merged_by_slug[slug]["description"]
                if l.get("logo_url"):
                    merged_by_slug[slug]["logo_url"] = l["logo_url"]
            else:
                merged_by_slug[slug] = l

        result = sorted(merged_by_slug.values(), key=lambda x: (not x.get("popular", False), x["name"]))
        _CATALOG_CACHE["data"] = result
        _CATALOG_CACHE["timestamp"] = now

        if category and category.lower() != "all":
            return [i for i in result if i.get("category", "").lower() == category.lower()]
        return result

    def list_connected_accounts(self) -> list[dict[str, Any]]:
        """Lists active connected accounts for the user."""
        headers = self._get_auth_headers()
        if not headers:
            return []

        try:
            resp = requests.get(
                f"{COMPOSIO_BACKEND_URL}/api/v3.1/connected_accounts",
                headers=headers,
                params={"limit": 100},
                timeout=15,
            )
            if resp.status_code == 200:
                data = resp.json()
                raw_items = data.get("items") or data.get("data") or []
                accounts = []
                for item in raw_items:
                    toolkit_info = item.get("toolkit") or {}
                    toolkit_slug = item.get("toolkit_slug") or (toolkit_info.get("slug") if isinstance(toolkit_info, dict) else None)
                    accounts.append({
                        "id": item.get("id") or item.get("nanoid"),
                        "toolkit_slug": (toolkit_slug or "").lower(),
                        "toolkit_name": (toolkit_info.get("name") if isinstance(toolkit_info, dict) else toolkit_slug) or "App",
                        "status": item.get("status", "ACTIVE"),
                        "user_id": item.get("user_id"),
                        "created_at": item.get("created_at") or item.get("createdAt"),
                        "account_name": item.get("label") or item.get("alias") or item.get("id"),
                    })
                return accounts
        except Exception as exc:
            logger.error(f"Error fetching connected accounts: {exc}")
        return []

    def initiate_connection(self, toolkit_slug: str, user_id: Optional[str] = None) -> dict[str, Any]:
        """Starts an OAuth / authorization link for a specific toolkit using Tool Router Session."""
        headers = self._get_auth_headers()
        if not headers:
            return {"success": False, "error": "Composio is not authenticated"}
        resolved_user_id = self._resolve_user_id(user_id)

        # 1. Primary: Tool Router Session flow (official Composio v3.1 standard)
        try:
            session_resp = requests.post(
                f"{COMPOSIO_BACKEND_URL}/api/v3.1/tool_router/session",
                headers={**headers, "Content-Type": "application/json"},
                json={"user_id": resolved_user_id, "manage_connections": {"enable": True}},
                timeout=15,
            )
            if session_resp.status_code in (200, 201):
                session_data = session_resp.json()
                session_id = session_data.get("session_id") or session_data.get("id")
                if session_id:
                    link_resp = requests.post(
                        f"{COMPOSIO_BACKEND_URL}/api/v3.1/tool_router/session/{session_id}/link",
                        headers={**headers, "Content-Type": "application/json"},
                        json={"toolkit": toolkit_slug.lower()},
                        timeout=15,
                    )
                    if link_resp.status_code in (200, 201):
                        link_data = link_resp.json()
                        redirect_url = link_data.get("redirect_url") or link_data.get("url")
                        if redirect_url:
                            return {
                                "success": True,
                                "redirect_url": redirect_url,
                                "connection_id": link_data.get("connected_account_id"),
                                "status": "INITIATED",
                            }
        except Exception as tr_exc:
            logger.debug(f"Tool Router session link failed: {tr_exc}")

        # 2. Secondary fallback: direct connected_accounts/link
        try:
            resp = requests.post(
                f"{COMPOSIO_BACKEND_URL}/api/v3.1/connected_accounts/link",
                headers={**headers, "Content-Type": "application/json"},
                json={"user_id": resolved_user_id, "toolkit": toolkit_slug.lower()},
                timeout=15,
            )
            if resp.status_code in (200, 201):
                data = resp.json()
                return {
                    "success": True,
                    "redirect_url": data.get("redirect_url") or data.get("url"),
                    "connection_id": data.get("id"),
                    "status": data.get("status", "INITIATED"),
                }
        except Exception as rest_exc:
            logger.error(f"REST authorize failed for {toolkit_slug}: {rest_exc}")

        return {"success": False, "error": f"Failed to generate authorization URL for {toolkit_slug}"}

    def disconnect_account(self, connection_id: str) -> dict[str, Any]:
        """Disconnects and removes a connected app account."""
        headers = self._get_auth_headers()
        if not headers:
            return {"success": False, "error": "Not authenticated"}

        try:
            resp = requests.delete(
                f"{COMPOSIO_BACKEND_URL}/api/v3.1/connected_accounts/{connection_id}",
                headers=headers,
                timeout=15,
            )
            if resp.status_code in (200, 204):
                return {"success": True}
            return {"success": False, "error": resp.text, "status_code": resp.status_code}
        except Exception as exc:
            logger.error(f"Error disconnecting account {connection_id}: {exc}")
            return {"success": False, "error": str(exc)}

    def execute_tool(
        self,
        tool_slug: str,
        arguments: dict[str, Any],
        connected_account_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Executes a tool action directly using the Composio v3.1 REST API."""
        headers = self._get_auth_headers()
        if not headers:
            return {"success": False, "error": "Composio is not authenticated"}

        url = f"{COMPOSIO_BACKEND_URL}/api/v3.1/tools/execute/{tool_slug.upper()}"
        payload: dict[str, Any] = {"arguments": arguments or {}}
        if connected_account_id:
            payload["connected_account_id"] = connected_account_id
        else:
            payload["user_id"] = self._resolve_user_id(user_id)

        try:
            resp = requests.post(url, headers={**headers, "Content-Type": "application/json"}, json=payload, timeout=30)
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "success": True,
                    "data": data.get("data") if "data" in data else data,
                    "log_id": data.get("log_id"),
                }
            else:
                return {
                    "success": False,
                    "error": resp.text,
                    "status_code": resp.status_code,
                }
        except Exception as exc:
            logger.error(f"Error executing Composio tool {tool_slug}: {exc}")
            return {"success": False, "error": str(exc)}

    def get_tool_info(self, tool_slug: str) -> dict[str, Any]:
        """Retrieves input schema, parameters, and metadata for a tool."""
        headers = self._get_auth_headers()
        if not headers:
            return {"success": False, "error": "Composio is not authenticated"}

        url = f"{COMPOSIO_BACKEND_URL}/api/v3.1/tools/{tool_slug.upper()}"
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code == 200:
                return {"success": True, "tool": resp.json()}
            return {"success": False, "error": resp.text, "status_code": resp.status_code}
        except Exception as exc:
            logger.error(f"Error getting tool info for {tool_slug}: {exc}")
            return {"success": False, "error": str(exc)}

    def list_toolkit_tools(self, toolkit_slug: str) -> list[dict[str, Any]]:
        """Lists all executable tools and actions available in a toolkit."""
        headers = self._get_auth_headers()
        if not headers:
            return []

        url = f"{COMPOSIO_BACKEND_URL}/api/v3.1/tools"
        try:
            resp = requests.get(
                url,
                headers=headers,
                params={"toolkit_slug": toolkit_slug.lower(), "limit": 100},
                timeout=15,
            )
            if resp.status_code == 200:
                data = resp.json()
                return data.get("items") or data.get("data") or []
        except Exception as exc:
            logger.error(f"Error listing tools for toolkit {toolkit_slug}: {exc}")
        return []

    def generate_mcp_url(self, toolkits: Optional[list[str]] = None) -> dict[str, Any]:
        """Generates a dynamic MCP (Model Context Protocol) server URL for specified toolkits."""
        headers = self._get_auth_headers()
        if not headers:
            return {"success": False, "error": "Composio is not authenticated"}

        url = f"{COMPOSIO_BACKEND_URL}/api/v3.1/mcp/servers/generate"
        payload: dict[str, Any] = {}
        if toolkits:
            payload["toolkits"] = [t.lower() for t in toolkits]

        try:
            resp = requests.post(url, headers={**headers, "Content-Type": "application/json"}, json=payload, timeout=20)
            if resp.status_code in (200, 201):
                data = resp.json()
                return {
                    "success": True,
                    "mcp_url": data.get("url") or data.get("mcp_url"),
                    "server_id": data.get("id") or data.get("server_id"),
                    "raw": data,
                }
            return {"success": False, "error": resp.text, "status_code": resp.status_code}
        except Exception as exc:
            logger.error(f"Error generating MCP server URL: {exc}")
            return {"success": False, "error": str(exc)}
