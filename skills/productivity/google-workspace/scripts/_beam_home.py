"""Resolve BEAM_HOME for standalone skill scripts.

Skill scripts may run outside the beam process (e.g. system Python,
nix env, CI) where ``beam_constants`` is not importable.  This module
provides the same ``get_beam_home()`` and ``display_beam_home()``
contracts as ``beam_constants`` without requiring it on ``sys.path``.

When ``beam_constants`` IS available it is used directly so that any
future enhancements (profile resolution, Docker detection, etc.) are
picked up automatically.  The fallback path replicates the core logic
from ``beam_constants.py`` using only the stdlib.

All scripts under ``google-workspace/scripts/`` should import from here
instead of duplicating the ``BEAM_HOME = Path(os.getenv(...))`` pattern.
"""

from __future__ import annotations

import os
from pathlib import Path

try:
    from beam_constants import display_beam_home
    from beam_constants import get_beam_home
except (ModuleNotFoundError, ImportError):

    def get_beam_home() -> Path:
        """Return the beam home directory (default: ~/.beam).

        Mirrors ``beam_constants.get_beam_home()``."""
        val = os.environ.get("BEAM_HOME", "").strip()
        return Path(val) if val else Path.home() / ".beam"

    def display_beam_home() -> str:
        """Return a user-friendly ``~/``-shortened display string.

        Mirrors ``beam_constants.display_beam_home()``."""
        home = get_beam_home()
        try:
            return "~/" + home.relative_to(Path.home()).as_posix()
        except ValueError:
            return str(home)
