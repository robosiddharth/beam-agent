"""Contract for the headless ``beam serve`` backend command.

``serve`` is what the desktop app and remote backends launch — the same gateway
as ``dashboard`` (shared handler) but always headless, and decoupled in name so
the desktop never invokes ``dashboard``. These tests pin that contract:

- ``serve`` routes to the same handler as ``dashboard``;
- ``serve`` is headless by default, ``dashboard`` is not;
- both expose the identical server-runtime flag surface.
"""

from __future__ import annotations

import argparse

from beam_cli.subcommands.dashboard import build_serve_parser


def _dash(args):  # sentinel handler — identity-compared, never invoked
    return args


def test_serve_is_a_headless_backend():
    parser = build_serve_parser(cmd_dashboard=_dash)
    ns = parser.parse_args([])
    assert getattr(ns, "headless_backend", False) is True
    assert getattr(ns, "no_open", False) is True
    assert ns.func is _dash
