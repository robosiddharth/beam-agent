"""tui_gateway test fixtures.

Several files here import ``tui_gateway.server`` inside a ``patch.dict("sys.modules", {"beam_constants":
MagicMock(...)})`` window so the module binds a fixed home. The server's import graph reaches
``agent.process_bootstrap`` → ``beam_bootstrap``, which is process boot: PM dependency activation reads
the real install root through ``beam_constants`` and exits the process when that is a MagicMock.
Importing it once here, before any window opens, keeps boot out of the mocked import.
"""

import pytest
import beam_bootstrap


@pytest.fixture(autouse=True)
def _stub_git_branch_probe(monkeypatch):
    """Stub git_probe.branch so RPC tests don't spawn subprocesses when constructing session info."""
    from tui_gateway import git_probe
    monkeypatch.setattr(git_probe, "branch", lambda _cwd: "main")
