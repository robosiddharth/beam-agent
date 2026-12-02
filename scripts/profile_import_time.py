#!/usr/bin/env python3
"""Profile `beam_cli.web_server` import self-times and `beam serve` boot + /api/ws latency."""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def profile_imports(top_n: int = 20) -> None:
    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-X", "importtime", "-c", "import beam_cli.web_server"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    elapsed = time.perf_counter() - t0
    rows: list[tuple[int, int, str]] = []
    for line in proc.stderr.splitlines():
        m = re.match(r"^import time:\s+(\d+)\s+\|\s+(\d+)\s+\|\s+(.+)$", line)
        if m:
            self_us = int(m.group(1))
            cum_us = int(m.group(2))
            mod = m.group(3).strip()
            rows.append((self_us, cum_us, mod))
    rows.sort(key=lambda r: r[0], reverse=True)
    print(f"import beam_cli.web_server total: {elapsed:.3f}s ({len(rows)} modules)")
    print(f"Top {top_n} modules by self-time:")
    for self_us, cum_us, mod in rows[:top_n]:
        print(f"  {self_us / 1000:7.1f} ms self | {cum_us / 1000:7.1f} ms cum | {mod}")


async def measure_ws_ready(port: int, token: str) -> float:
    import websockets

    uri = f"ws://127.0.0.1:{port}/api/ws?token={token}"
    t0 = time.perf_counter()
    async with websockets.connect(uri, open_timeout=10) as ws:
        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout=15)
            msg = json.loads(raw)
            if (
                msg.get("event") == "gateway.ready"
                or msg.get("type") == "gateway.ready"
                or (isinstance(msg.get("params"), dict) and msg["params"].get("type") == "gateway.ready")
            ):
                return time.perf_counter() - t0


def profile_boot() -> None:
    token = "beam-profile-token"
    with tempfile.TemporaryDirectory(prefix="beam-prof-", ignore_cleanup_errors=True) as tmp:
        env = os.environ.copy()
        env["BEAM_HOME"] = tmp
        env["BEAM_DASHBOARD_SESSION_TOKEN"] = token
        env["PYTHONUNBUFFERED"] = "1"
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            [sys.executable, "-m", "beam_cli.main", "serve", "--port", "0"],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            ready_time: float | None = None
            port: int | None = None
            assert proc.stdout is not None
            for line in proc.stdout:
                if "BEAM_BACKEND_READY" in line:
                    ready_time = time.perf_counter() - t0
                    m_port = re.search(r"port=(\d+)", line)
                    if m_port:
                        port = int(m_port.group(1))
                    break
            if ready_time is None or port is None:
                err = proc.stderr.read() if proc.stderr else ""
                raise RuntimeError(f"BEAM_BACKEND_READY not observed (stderr={err[:500]})")
            ws_elapsed = asyncio.run(measure_ws_ready(port, token))
            print(f"Spawn -> BEAM_BACKEND_READY: {ready_time:.3f}s (port={port})")
            print(f"READY -> gateway.ready:      {ws_elapsed:.3f}s")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    profile_imports()
    print()
    profile_boot()
