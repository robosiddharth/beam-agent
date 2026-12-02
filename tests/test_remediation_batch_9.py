# Regression tests for PROMPT 9 minimal fixes (R7 + F-R1).

"""Covers the two minimal fixes applied in PROMPT 9 Batch 1.

- R7 (setup.py:34): duplicate BEAM_NIX_BUILD check deduped.
- F-R1 (plugin_catalog.py:84-85,108): duplicate requires_beam field/key deduped.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_setup_nix_build_flag_is_bool():
    # Behavior-only: run the interpreter import that setup.py performs at load
    # time. Importing `setup` executes setup(); use a subprocess so argv parsing
    # does not affect this test process. The flag must be a bool derived from env.
    code = (
        "import os, importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('beam_setup_mod', 'setup.py')\n"
        "mod = importlib.util.module_from_spec(spec)\n"
        "sys.argv = ['setup.py', '--version']\n"
        "try:\n"
        "    spec.loader.exec_module(mod)\n"
        "except SystemExit:\n"
        "    pass\n"
        "print(repr(mod._IN_NIX_BUILD))\n"
    )
    env = dict(os.environ)
    env["BEAM_NIX_BUILD"] = "1"
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True, cwd=str(Path(__file__).parent.parent), env=env, timeout=60, check=False,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip().splitlines()[-1] == "True"

    env["BEAM_NIX_BUILD"] = "0"
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True, cwd=str(Path(__file__).parent.parent), env=env, timeout=60, check=False,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip().splitlines()[-1] == "False"


def test_plugin_catalog_requires_beam_single_key():
    from beam_cli.plugin_catalog import PluginCatalogEntry

    entry = PluginCatalogEntry(
        name="x", repo="https://github.com/a/b", sha="a" * 40,
        description="d", maintainer="m", requires_beam="1.0",
    )
    d = entry.to_dict()
    assert d["requires_beam"] == "1.0"
    assert list(d.keys()).count("requires_beam") == 1
    # dataclass declares the field once
    fields = [f.name for f in entry.__dataclass_fields__.values()]
    assert fields.count("requires_beam") == 1
