"""Exercise the desktop backend and authentication in the installed image."""
from __future__ import annotations

import json
import secrets
import subprocess
import time

from tests.docker.conftest import docker_exec_sh, start_container


def test_backend_not_running_by_default(built_image: str, container_name: str) -> None:
    start_container(built_image, container_name, cmd="sleep 60")
    probe = docker_exec_sh(container_name, """python -c 'import socket
with socket.socket() as s:
    assert s.connect_ex(("127.0.0.1", 9119)) != 0'
""")
    assert probe.returncode == 0, probe.stderr


def _http_probe(
    container: str,
    path: str,
    *,
    deadline_s: float = 60.0,
) -> tuple[int, str]:
    """Poll ``http://127.0.0.1:9119<path>`` from inside the container.

    Returns ``(status_code, body)`` as soon as the dashboard answers any
    HTTP response — 200, 401, 503, anything. The image doesn't ship
    ``curl`` but the venv's stdlib ``urllib`` is good enough; we use a
    proper ``try``/``except`` to intercept ``HTTPError`` because
    ``urlopen`` raises on 4xx/5xx, and we treat those as legitimate
    responses (the OAuth gate's 401 IS the success signal for the
    gate-engaged test).

    Connection errors (uvicorn still starting, fail-closed exited) keep
    the poll loop running until ``deadline_s`` elapses.

    The probe Python program is fed over stdin (``python -``) rather
    than ``python -c`` so we can use proper multi-line syntax with
    ``try``/``except`` blocks without escaping hell.

    Raises ``AssertionError`` on timeout.
    """
    py_program = f"""\
import urllib.request, urllib.error
req = urllib.request.Request("http://127.0.0.1:9119{path}")
try:
    r = urllib.request.urlopen(req, timeout=5)
    print(r.status)
    print(r.read().decode(), end="")
except urllib.error.HTTPError as h:
    print(h.code)
    print(h.read().decode(), end="")
"""
    # Feed the program over stdin via a heredoc so docker_exec_sh's
    # single bash string stays clean. The 'PY' delimiter is quoted to
    # disable shell expansion inside the heredoc body.
    probe = (
        "/opt/beam/.venv/bin/python - <<'PY'\n"
        f"{py_program}"
        "PY"
    )
    end = time.monotonic() + deadline_s
    last_err = ""
    while time.monotonic() < end:
        r = docker_exec_sh(container, probe, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            lines = r.stdout.split("\n", 1)
            try:
                status = int(lines[0].strip())
                body = lines[1] if len(lines) > 1 else ""
                return status, body
            except (ValueError, IndexError) as exc:
                last_err = f"parse: {exc!r} / stdout={r.stdout!r}"
        else:
            last_err = f"rc={r.returncode} stderr={r.stderr!r}"
        time.sleep(0.5)
    logs = subprocess.run(["docker", "logs", "--tail", "30", container], capture_output=True,
                          text=True, timeout=10, check=False)
    raise AssertionError(
        f"Probe of {path} never returned HTTP within {deadline_s}s; "
        f"last error: {last_err}\n{logs.stderr}"
    )


def test_serve_auth_gate_on_non_loopback_bind(built_image: str, container_name: str) -> None:
    # No port is published. Probe the real server from inside the isolated container.
    subprocess.run([
        "docker", "run", "-d", "--network", "none", "--name", container_name,
        "-e", "BEAM_DESKTOP=1", "-e", "BEAM_DASHBOARD_SESSION_TOKEN=" + secrets.token_hex(32),
        "-e", "BEAM_DASHBOARD_BASIC_AUTH_USERNAME=test",
        "-e", "BEAM_DASHBOARD_BASIC_AUTH_PASSWORD=" + secrets.token_urlsafe(32),
        built_image, "serve", "--host", "0.0.0.0",
    ], check=True, timeout=60)
    code, body = _http_probe(container_name, "/api/auth/providers")
    assert code == 200, body
    assert "basic" in [p["name"] for p in json.loads(body)["providers"]], body
    code, body = _http_probe(container_name, "/api/sessions")
    assert code == 401, body
    code, body = _http_probe(container_name, "/api/status")
    assert code == 200 and json.loads(body)["auth_required"] is True, body
    assert docker_exec_sh(container_name, "test ! -d /run/beam-gateways/gateway-default").returncode == 0


def test_insecure_flag_cannot_bypass_required_auth(built_image: str) -> None:
    result = subprocess.run([
        "docker", "run", "--rm", "--network", "none",
        "-e", "BEAM_DESKTOP=1", "-e", "BEAM_DASHBOARD_SESSION_TOKEN=" + secrets.token_hex(32),
        "-e", "BEAM_DASHBOARD_INSECURE=1", built_image, "serve", "--host", "0.0.0.0", "--insecure",
    ], capture_output=True, text=True, timeout=90, check=False)
    assert result.returncode != 0
    assert "Configure an auth provider" in result.stderr + result.stdout, result.stderr
