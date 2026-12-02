"""Smoke tests for the final batch of subcommand builders extracted from main().

These groups either imported their handler from a sibling module inside the
parser block (moa, fallback, migrate, bundles, checkpoints, secrets, egress) or
carried a closure handler that only closed over its own parser (browser,
computer-use, sessions). The closures moved verbatim into the builder.
"""

from __future__ import annotations

import argparse


from beam_cli.subcommands.computer_use import build_computer_use_parser


def _tree():
    parser = argparse.ArgumentParser(prog="beam")
    return parser, parser.add_subparsers(dest="command")


def test_computer_use_no_action_prints_help(capsys):
    parser, sub = _tree()
    build_computer_use_parser(sub)
    ns = parser.parse_args(["computer-use"])
    ns.func(ns)
    assert "install" in capsys.readouterr().out
