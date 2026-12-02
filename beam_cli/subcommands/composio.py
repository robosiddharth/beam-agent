"""``beam composio`` subcommand parser."""

from __future__ import annotations


def build_composio_parser(subparsers) -> None:
    """Attach the ``composio`` subcommand to ``subparsers``."""
    from beam_cli.composio_cmd import cmd_composio

    parser = subparsers.add_parser(
        "composio",
        help="Connect and manage 250+ app integrations via Composio (Slack, GitHub, Gmail, etc.)",
        description="Authenticate with Composio, browse apps, and manage connected accounts for your Beam agent."
    )
    actions = parser.add_subparsers(dest="composio_action")

    # login
    login_p = actions.add_parser("login", help="Log in to Composio via browser")
    login_p.add_argument("--no-browser", action="store_true", help="Print the URL instead of opening browser automatically")

    # set-key
    key_p = actions.add_parser("set-key", help="Manually set a Composio API key")
    key_p.add_argument("key", help="Composio API key (starts with uak_...)")

    # status / whoami
    actions.add_parser("status", aliases=["whoami"], help="Check Composio authentication and connected accounts")

    # apps / list
    apps_p = actions.add_parser("apps", aliases=["list", "ls"], help="List available integrations and their connection status")
    apps_p.add_argument("--category", "-c", help="Filter by category (e.g. Communication, Productivity, Developer Tools)")

    # accounts
    actions.add_parser("accounts", help="List active connected accounts")

    # connect
    conn_p = actions.add_parser("connect", help="Connect an app account in your browser (e.g. slack, github, gmail)")
    conn_p.add_argument("app", help="App slug to connect (e.g. slack, github, gmail, jira, linear)")
    conn_p.add_argument("--no-browser", action="store_true", help="Print auth URL without opening browser")

    # disconnect
    disc_p = actions.add_parser("disconnect", aliases=["rm"], help="Disconnect an app account")
    disc_p.add_argument("target", help="App slug or connection ID to disconnect")

    parser.set_defaults(func=cmd_composio)
