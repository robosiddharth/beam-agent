"""Cheap, side-effect-light helpers every CLI boot path needs.

Both lived in the terminal launcher until it was removed. Neither is
terminal-specific:

* ``pin_kanban_board_env`` keeps in-process tools and shelled-out
  ``beam kanban`` calls on the same board for any in-process agent turn. A
  concurrent ``boards switch`` from another session can otherwise flip the
  global board file mid-turn, so the same chat hits board A through its tools
  and board B through its shell (#20074).
* ``sync_bundled_skills_quietly`` seeds the bundled skill library before the
  first prompt is built.

Failures are swallowed on purpose: neither is a hard dependency, and a boot
path must never die because an env pin or a seed copy failed.
"""

from __future__ import annotations

import contextlib
import os


def pin_kanban_board_env() -> None:
    """Pin the active kanban board into ``BEAM_KANBAN_BOARD``.

    An explicit value already in the environment always wins, so a parent
    process (the kanban dispatcher, a supervised worker) keeps ownership.
    """
    if os.environ.get("BEAM_KANBAN_BOARD"):
        return
    with contextlib.suppress(Exception):
        from beam_cli.kanban_db import get_current_board

        os.environ["BEAM_KANBAN_BOARD"] = get_current_board()


def sync_bundled_skills_quietly() -> None:
    """Seed the active profile's ``skills/`` directory with the bundled library.

    Idempotent and milliseconds when already synced; skills are an enhancement,
    not a hard dependency, so a failure here is never fatal.
    """
    with contextlib.suppress(Exception):
        from tools.skills_sync import sync_skills

        sync_skills(quiet=True)
