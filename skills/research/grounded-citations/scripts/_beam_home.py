"""Resolve BEAM_HOME for standalone skill scripts.

Skill scripts may run outside the beam process (system Python, nix env,
CI) where ``beam_constants`` is not importable.  This module provides the
same ``get_beam_home()`` contract without requiring it on ``sys.path``.

When ``beam_constants`` IS available it is used directly so profile
resolution and any future enhancements are picked up automatically.
"""

from __future__ import annotations

import os
from pathlib import Path

try:
    from beam_constants import get_beam_home
except (ModuleNotFoundError, ImportError):

    def get_beam_home() -> Path:
        """Return the beam home directory (default: ``~/.beam``)."""
        val = os.environ.get("BEAM_HOME", "").strip()
        return Path(val) if val else Path.home() / ".beam"
