"""Isolated PROMPT 23 CDP redirect pre-flight proof (no production code)."""
import asyncio
import json
import socket
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import websockets

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PORTS = (18901, 18902, 18903)  # A, B, C - distinct origins
PAUSED = []
COUNTERS = {"A": 0, "B": 0, "C": 0}
LOG = []


def handler(port_name, code, location=None):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            COUNTERS[port_name] += 1
            LOG.append(f"{port_name} GET {self.path} #{COUNTERS[port_name]}")
            self.send_response(code)
            if location:
                self.send_header("Location", location)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *a):
            pass

    return H


def start_servers():
    servers = []
    specs = [
        ("A", PORTS[0], 302, f"http://127.0.0.1:{PORTS[1]}/final"),
        ("B", PORTS[1], 200, None),
        ("C", PORTS[2], 200, None),
    ]
    for name, port, code, loc in specs:
        srv = ThreadingHTTPServer(("127.0.0.1", port), handler(name, code, loc))
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        servers.append(srv)
    return servers


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    _, p = s.getsockname()
    s.close()
    return p


async def main():
    servers = start_servers()
    await asyncio.sleep(0.5)
    cdp_port = free_port()
    tmp = tempfile.mkdtemp(prefix="cdp-proof-")
    proc = subprocess.Popen(  # noqa: ASYNC220
        [CHROME, "--headless=new", "--disable-gpu", "--remote-debugging-port=" + str(cdp_port),
         "--remote-debugging-address=127.0.0.1", "--user-data-dir=" + tmp,
         "--remote-allow-origins=*", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import urllib.request
        ws_url = None
        for _ in range(40):
            await asyncio.sleep(0.5)
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list") as r:  # noqa: ASYNC210
                    data = json.loads(r.read())
                    pages = [d for d in (data if isinstance(data, list) else []) if d.get("type") == "page"]
                    if pages:
                        ws_url = pages[0]["webSocketDebuggerUrl"]
                        break
            except Exception:
                pass
        assert ws_url, "CDP endpoint not ready"
        print(f"CDP ws ready on port {cdp_port}")
        async with websockets.connect(ws_url, max_size=1 << 24) as ws:

            async def cmd(method, params=None):
                msg_id = cmd.n = getattr(cmd, "n", 0) + 1
                await ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
                while True:
                    ev = json.loads(await ws.recv())
                    if ev.get("id") == msg_id:
                        return ev
                    if ev.get("method") == "Fetch.requestPaused":
                        PAUSED.append(ev.get("params", {}))

            await cmd("Page.enable")
            await cmd("Fetch.enable", {"patterns": [{"resourceType": "Document", "requestStage": "Request"}]})
            print("Fetch.enable Document/Request: OK")

            # Scenario A: initial navigation intercepted before tx
            COUNTERS["A"] += 0
            dict(COUNTERS)
            nav_id = await cmd("Page.navigate", {"url": f"http://127.0.0.1:{PORTS[0]}/start"})
            await asyncio.sleep(2)
            print(f"Invalid: nav result {nav_id} PAUSED={len(PAUSED)} A={COUNTERS['A']} B={COUNTERS['B']}")

            # Drain paused: continue all with redirect detection
            for p in PAUSED:
                rid = p.get("requestId")
                await ws.send(json.dumps({"id": 9000, "method": "Fetch.continueRequest", "params": {"requestId": rid}}))
                try:
                    await asyncio.wait_for(ws.recv(), timeout=0.5)
                except Exception:
                    pass
            PAUSED.clear()
            await asyncio.sleep(2)
            print(f"A-after-continue: A={COUNTERS['A']} B={COUNTERS['B']} C={COUNTERS['C']} LOG={LOG}")
            COUNTERS["B"]

            # Scenario B: paused redirect again, then FAIL it -> B must stay 0 requests for the fail path
            PAUSED.clear()
            COUNTERS["B"] = 0
            await cmd("Page.navigate", {"url": f"http://127.0.0.1:{PORTS[0]}/start2"})
            await asyncio.sleep(2)
            print(f"ScenarioB PAUSED={len(PAUSED)} names={[p.get('request', {}).get('url') for p in PAUSED]}")
            # Fail any paused cross-origin Document (do not continue)
            for p in PAUSED:
                rid = p.get("requestId")
                await ws.send(json.dumps({"id": 9001, "method": "Fetch.failRequest", "params": {"requestId": rid, "errorReason": "Aborted"}}))
            await asyncio.sleep(1)
            print(f"ScenarioB failed: B counter={COUNTERS['B']} (expect 0)")
            print(f"RESULT BDeclined_Zerorcce={COUNTERS['B'] == 0}")
    finally:
        proc.terminate()
        for s in servers:
            s.shutdown()
        print(f"LOG: {LOG}")
        print("COUNTERS:", COUNTERS)


asyncio.run(main())
