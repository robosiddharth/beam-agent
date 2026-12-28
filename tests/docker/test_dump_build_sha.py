"""The installed runtime must identify the exact revision used for the Docker image."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess


def _read_stamp_commit_from_image(image: str) -> str | None:
    """Return the stamp commit from the image, or None when absent/unusable."""
    r = subprocess.run(
        [
            "docker", "run", "--rm", "--entrypoint", "cat", image,
            "/opt/beam/install-stamp.json",
        ],
        capture_output=True, text=True, timeout=30,
        check=False,
    )
    if r.returncode != 0:
        return None
    try:
        commit = json.loads(r.stdout).get("commit") or ""
    except ValueError:
        return None
    # An all-zero commit is the writer's fallback placeholder, and
    # version_info skips it the same way.
    if not commit or set(commit) == {"0"}:
        return None
    return commit


def test_runtime_reports_stamp_commit_when_present(built_image: str) -> None:
    stamped = _read_stamp_commit_from_image(built_image)
    # docker.yml writes this build input before building and testing the image.
    # Read the independent input: the canonical runner scrubs CI/GITHUB_SHA.
    source_stamp = Path(__file__).resolve().parents[2] / "install-stamp.json"
    if os.environ.get("BEAM_TEST_IMAGE"):
        assert source_stamp.is_file(), "prebuilt image requires its checkout build stamp"
    if source_stamp.is_file():
        expected = json.loads(source_stamp.read_text(encoding="utf-8-sig"))["commit"]
        assert re.fullmatch(r"[0-9a-f]{40}", expected), "invalid expected build commit"
        assert stamped == expected, "image lost or changed its build provenance"
    if stamped is not None:
        assert re.fullmatch(r"[0-9a-f]{40}", stamped), "malformed image stamp commit"
    probe = subprocess.run([
        "docker", "run", "--rm", "--network", "none", "--user", "beam",
        "--entrypoint", "/opt/beam/.venv/bin/python", built_image, "-c",
        "import json; from beam_cli.version_info import get_code_identity; print(json.dumps(get_code_identity()))",
    ], capture_output=True, text=True, timeout=60, check=True)
    identity = json.loads(probe.stdout)
    assert identity["sha"] == stamped
    assert identity["short_sha"] == (stamped[:8] if stamped else None)
