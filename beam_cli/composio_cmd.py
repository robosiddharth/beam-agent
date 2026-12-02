"""``beam composio`` CLI command implementation.

Provides subcommands for Composio authentication, browsing apps,
initiating connections, and managing linked accounts.
"""

from __future__ import annotations

import argparse
import sys
import time
import webbrowser
from typing import Any, List, Optional

from beam_services.composio_service import ComposioService


def cmd_composio(args: argparse.Namespace) -> int:
    """Dispatches `beam composio` actions."""
    action = getattr(args, "composio_action", None)
    if not action or action in ("help",):
        print("Usage: beam composio <login|apps|accounts|connect|disconnect|status|set-key>")
        print("Run `beam composio --help` for full command line options.")
        return 0

    service = ComposioService.get_instance()

    if action == "login":
        return _handle_login(service, args)
    elif action in ("apps", "list", "ls"):
        return _handle_list_apps(service, args)
    elif action in ("accounts",):
        return _handle_list_accounts(service, args)
    elif action == "connect":
        return _handle_connect(service, args)
    elif action in ("disconnect", "rm"):
        return _handle_disconnect(service, args)
    elif action in ("status", "whoami"):
        return _handle_status(service, args)
    elif action == "set-key":
        return _handle_set_key(service, args)
    else:
        print(f"Unknown composio action: {action}")
        return 1


def _handle_login(service: ComposioService, args: argparse.Namespace) -> int:
    print("Initiating Composio login session...")
    res = service.create_auth_session()
    if not res.get("success"):
        print(f"Error initiating login: {res.get('error')}", file=sys.stderr)
        return 1

    session_id = res["session_id"]
    login_url = res["login_url"]
    code = res.get("code")

    print(f"\nPlease authorize Beam in your browser:")
    print(f"  URL:  {login_url}")
    if code:
        print(f"  Code: {code}")

    # Try opening browser automatically unless --no-browser passed
    if not getattr(args, "no_browser", False):
        try:
            webbrowser.open(login_url)
        except Exception:
            pass

    print("\nWaiting for authorization in browser (Ctrl+C to cancel)...", end="", flush=True)

    max_polls = 120  # 4 minutes
    for _ in range(max_polls):
        time.sleep(2.0)
        print(".", end="", flush=True)
        poll_res = service.poll_auth_session(session_id)
        if poll_res.get("completed"):
            print("\n\n✓ Successfully authenticated with Composio!")
            print("Your credentials have been securely saved to ~/.beam/composio.json")
            return 0
        if poll_res.get("status") in ("failed", "expired", "error"):
            print(f"\n\nLogin session {poll_res.get('status')}: {poll_res.get('error')}", file=sys.stderr)
            return 1

    print("\n\nLogin session timed out. Please try again.", file=sys.stderr)
    return 1


def _handle_set_key(service: ComposioService, args: argparse.Namespace) -> int:
    key = getattr(args, "key", None)
    if not key:
        print("Please provide an API key: beam composio set-key <api_key>", file=sys.stderr)
        return 1
    service.set_api_key(key)
    print("✓ Composio API key saved successfully.")
    return 0


def _handle_status(service: ComposioService, args: argparse.Namespace) -> int:
    status = service.get_status()
    if not status.get("authenticated"):
        print("Composio: Not connected")
        print("Run `beam composio login` to connect your Composio account.")
        return 0

    print("Composio: Connected")
    print(f"API Key:  {status.get('api_key_masked')}")
    print(f"Status:   {status.get('status')}")

    # Show connected accounts
    accounts = service.list_connected_accounts()
    print(f"Active Connected Apps: {len(accounts)}")
    for acc in accounts:
        print(f"  • {acc.get('toolkit_name', 'App')} ({acc.get('toolkit_slug')}) - ID: {acc.get('id')}")
    return 0


def _handle_list_apps(service: ComposioService, args: argparse.Namespace) -> int:
    category = getattr(args, "category", None)
    toolkits = service.list_toolkits(category=category)
    accounts = service.list_connected_accounts()
    connected_slugs = {a.get("toolkit_slug", "").lower() for a in accounts}

    print(f"\nComposio App Directory ({len(toolkits)} apps available):\n")
    print(f"{'App':<20} {'Category':<20} {'Status':<15} {'Description'}")
    print("-" * 80)

    for tk in toolkits:
        slug = tk.get("slug", "")
        name = tk.get("name", slug)
        cat = tk.get("category", "General")
        is_conn = slug in connected_slugs
        status_str = "CONNECTED" if is_conn else "Available"
        desc = tk.get("description", "")
        if len(desc) > 40:
            desc = desc[:37] + "..."
        print(f"{name:<20} {cat:<20} {status_str:<15} {desc}")

    print("\nTo connect an app, run: beam composio connect <app_name>")
    return 0


def _handle_list_accounts(service: ComposioService, args: argparse.Namespace) -> int:
    accounts = service.list_connected_accounts()
    if not accounts:
        print("No connected accounts found.")
        print("To connect an app, run: beam composio connect <app_name>")
        return 0

    print(f"\nConnected Composio Accounts ({len(accounts)}):\n")
    print(f"{'App':<18} {'Account Name':<25} {'Connection ID':<30} {'Status'}")
    print("-" * 85)
    for acc in accounts:
        name = acc.get("toolkit_name") or acc.get("toolkit_slug") or "App"
        acc_name = acc.get("account_name") or "default"
        cid = acc.get("id") or ""
        status = acc.get("status") or "ACTIVE"
        print(f"{name:<18} {acc_name:<25} {cid:<30} {status}")
    return 0


def _handle_connect(service: ComposioService, args: argparse.Namespace) -> int:
    app = getattr(args, "app", None)
    if not app:
        print("Please specify an app: beam composio connect <app_name>", file=sys.stderr)
        return 1

    app_clean = app.strip().lower()
    print(f"Generating connection link for {app_clean}...")
    res = service.initiate_connection(app_clean)

    if not res.get("success"):
        print(f"Error initiating connection: {res.get('error')}", file=sys.stderr)
        return 1

    redirect_url = res.get("redirect_url")
    print(f"\nPlease authenticate {app_clean.capitalize()} in your browser:")
    print(f"  {redirect_url}\n")

    if not getattr(args, "no_browser", False):
        try:
            webbrowser.open(redirect_url)
        except Exception:
            pass

    print(f"Once authorized in your browser, {app_clean.capitalize()} tools will be immediately available in Beam.")
    return 0


def _handle_disconnect(service: ComposioService, args: argparse.Namespace) -> int:
    target = getattr(args, "target", None)
    if not target:
        print("Please specify an app slug or connection ID to disconnect: beam composio disconnect <target>", file=sys.stderr)
        return 1

    accounts = service.list_connected_accounts()
    # Match by ID or by slug
    matching = [a for a in accounts if a.get("id") == target or a.get("toolkit_slug", "").lower() == target.lower()]

    if not matching:
        # Try disconnecting directly as ID
        res = service.disconnect_account(target)
    else:
        conn_id = matching[0]["id"]
        res = service.disconnect_account(conn_id)

    if res.get("success"):
        print(f"✓ Successfully disconnected {target}.")
        return 0
    else:
        print(f"Failed to disconnect: {res.get('error')}", file=sys.stderr)
        return 1
