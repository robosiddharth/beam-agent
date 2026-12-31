"""Booting the HTTP routes should not initialize the session storage stack."""

import subprocess
import sys
from pathlib import Path


def test_routes_defer_storage_until_first_session_read(tmp_path):
    import os

    code = """
import sys
from beam_cli import web_server
from beam_cli.web_server_sessions import _session_latest_descendant
assert web_server.app.routes
assert 'beam_state' not in sys.modules
assert 'beam_state_common' not in sys.modules
from beam_state import SessionDB
db = SessionDB()
try:
    db.create_session('original', 'cli')
    db.create_session('continuation', 'cli', parent_session_id='original')
    assert _session_latest_descendant('original', db) == ('continuation', ['original', 'continuation'])
finally:
    db.close()
"""
    subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, "BEAM_HOME": str(tmp_path)},
        check=True,
        timeout=90,
    )
