"""``beam login`` subcommand parser."""

from __future__ import annotations

import argparse
from typing import Callable


def build_login_parser(subparsers, *, cmd_login: Callable) -> None:
    """Attach the deprecated ``login`` subcommand (handler only prints a deprecation notice).

    Kept registered so old scripts get the actionable message instead of argparse's
    ``invalid choice``. Registered WITHOUT ``help=`` so it is omitted from ``beam --help``
    (``help=SUPPRESS`` leaks ``==SUPPRESS==`` for top-level subparsers on 3.12+). ``--provider``
    takes ANY value (no ``choices=``) so the handler is reached rather than argparse erroring.
    """
    login_parser = subparsers.add_parser(
        "login",
        description="Deprecated. Use `beam auth` to manage credentials, "
            "`beam model` to select a provider, or `beam setup` for full setup.")
    login_parser.add_argument(
        "--provider", default=None, help="(deprecated) Provider name; ignored — see `beam model`")
    login_parser.add_argument("--portal-url", help=argparse.SUPPRESS)
    login_parser.add_argument("--inference-url", help=argparse.SUPPRESS)
    login_parser.add_argument("--client-id", default=None, help=argparse.SUPPRESS)
    login_parser.add_argument("--scope", default=None, help=argparse.SUPPRESS)
    login_parser.add_argument("--no-browser", action="store_true", help=argparse.SUPPRESS)
    login_parser.add_argument("--timeout", type=float, default=15.0, help=argparse.SUPPRESS)
    login_parser.add_argument("--ca-bundle", help=argparse.SUPPRESS)
    login_parser.add_argument("--insecure", action="store_true", help=argparse.SUPPRESS)
    login_parser.set_defaults(func=cmd_login)
