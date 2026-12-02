"""Invariant and E2E tests for instant `beam serve` boot and /api/ws readiness."""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import time


def test_warm_backend_modules_loads_all_heavy_modules() -> None:
    from beam_cli.web_server_boot import HEAVY_BACKEND_MODULES, warm_backend_modules

    warm_backend_modules()
    for mod in HEAVY_BACKEND_MODULES:
        assert mod in sys.modules, f"{mod} was not warmed into sys.modules"


def test_route_precedence_preserved_and_plugin_fallback_before_spa() -> None:
    from beam_cli.web_server import app

    route_paths = [getattr(r, "path", "") for r in app.router.routes]
    assert "/api/plugins/{name}/{path:path}" in route_paths
    assert "/{full_path:path}" in route_paths
    assert route_paths.index("/api/plugins/{name}/{path:path}") < route_paths.index("/{full_path:path}")

    # Literal paths must precede templated siblings.
    if "/api/sessions/bulk-delete" in route_paths and "/api/sessions/{session_id}" in route_paths:
        assert route_paths.index("/api/sessions/bulk-delete") < route_paths.index("/api/sessions/{session_id}")


def test_e2e_serve_ready_then_ws_gateway_ready_is_fast() -> None:
    import websockets

    token = "e2e-boot-test-token"
    with tempfile.TemporaryDirectory(prefix="beam-e2e-", ignore_cleanup_errors=True) as tmp:
        env = os.environ.copy()
        env["BEAM_HOME"] = tmp
        env["BEAM_DASHBOARD_SESSION_TOKEN"] = token
        env["PYTHONUNBUFFERED"] = "1"
        proc = subprocess.Popen(
            [sys.executable, "-m", "beam_cli.main", "serve", "--port", "0"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            port: int | None = None
            assert proc.stdout is not None
            deadline = time.monotonic() + 30.0
            for line in proc.stdout:
                if "BEAM_BACKEND_READY" in line:
                    m = re.search(r"port=(\d+)", line)
                    if m:
                        port = int(m.group(1))
                    break
                if time.monotonic() > deadline:
                    break
            assert port is not None, "BEAM_BACKEND_READY not emitted in time"

            async def _wait_ready() -> tuple[list[str], float]:
                uri = f"ws://127.0.0.1:{port}/api/ws?token={token}"
                t0 = time.perf_counter()
                events: list[str] = []
                async with websockets.connect(uri, open_timeout=5) as ws:
                    while True:
                        raw = await asyncio.wait_for(ws.recv(), timeout=5)
                        msg = json.loads(raw)
                        ev = (msg.get("params") or {}).get("type")
                        if ev:
                            events.append(ev)
                        if ev == "gateway.ready":
                            return events, time.perf_counter() - t0

            events, ws_elapsed = asyncio.run(_wait_ready())
            assert "backend.initializing" in events
            assert "gateway.ready" in events
            assert ws_elapsed < 3.0, f"READY -> gateway.ready took {ws_elapsed:.2f}s"
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
