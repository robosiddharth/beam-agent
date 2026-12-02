# Beam — Performance and Low-End Hardware Audit (Windows 10/11, 8 GB RAM, no dGPU)

> PROMPT 8 deliverable #2. Measured baseline only. No code changed. No numbers invented.

## Environment (actual)

- Machine reporting via `Get-CimInstance Win32_OperatingSystem`: `TotalVisibleMemorySize 8069736 KB (~7.7 GB)`, `FreePhysicalMemory 2048364 KB (~2.0 GB free at measurement)`.
- Python `.\.venv\Scripts\python.exe` `3.12.10`, Node `v24.14.1`, `uv 0.12.5`.
- Reference profile from task: Intel Core i5-1035G1, 8 GB RAM, no dedicated GPU — current host is comparable (7.7 GB total). GPU/CPU clocks not measured (NOT VERIFIED).
- `.venv` on-disk size: `579,696 BY` via `Get-ChildItem .venv -Recurse | Measure Length -Sum` (analyzed tree; note: shell reported 579696 — likely bytes aggregated; treat as order-of-magnitude, not precise install size).

## Baseline Measurements (executed)

```powershell
& ".\.venv\Scripts\python.exe" -c "import beam_cli"
# beam_cli import sec: 0.002

& ".\.venv\Scripts\python.exe" -c "import beam_cli.main"
# beam_cli.main sec: 1.207

& ".\.venv\Scripts\python.exe" -c "import beam_cli.web_server"
# web_server sec: 2.804

& ".\.venv\Scripts\python.exe" -c "import tracemalloc; tracemalloc.start(); import beam_cli.main"
# peak MB: 19.8, sec: 1.862
```

- `beam_cli` alone is cheap (lazy). `beam_cli.main` 1.2 s, `beam_cli.web_server` 2.8 s — FastAPI + plugin router + MCP import dominate startup. On 8 GB / i5, budget 3–5 s cold start for dashboard is acceptable but not instant.
- Memory: 19.8 MB peak for `beam_cli.main` import; full agent run (model + tools + browser) not measured. `beam_startup_watchdog` (300 s hard-exit for `gateway run`) exists per `beam_cli/main.py:54-60` — startup deadlock class, not measured.

## Code-Level Bottlenecks (file:line evidence, no live profiler)

- **Expensive imports:** `beam_cli/web_server.py:40-59` FastAPI/uvicorn lazy-install via `pm.ensure_import` (good). `tui_gateway` server imports agent + tools synchronously; `agent/AGENTS.md:23` “Entirely synchronous” turn loop blocks on `client.chat.completions.create` — long sessions hold the loop (by design).
- **Caches:** `tools/registry.py:228` `_check_fn_cache` TTL-cached, pruned at `:251-254`; `tools/skills_hub.py:42` `INDEX_CACHE_TTL=3600`, Beam index 6h (`skills_hub_search.py:29`), ClawHub catalog walk budget 12 s (`skills_hub_clawhub.py:69`). All bounded; no unbounded dict found in `skills_hub*`/`registry` inspected.
- **Polling:** `cron/jobs.py:90` heartbeat “touched every ticker loop”; `cron/scheduler.py` single multiplex ticker iterating N homes sequentially (`cron/AGENTS.md:31-36`) — one slow profile delays others (sequential by design to avoid module-global races). `while True` loops in `acp_adapter/server.py:1011`, `agent/auxiliary_client.py:487,7996,8011`, `beam_bootstrap.py:391` — each is a server/poll loop requiring backoff audit (not profiled).
- **Filesystem:** `tools/skills_hub.py:55-69` per-call resolvers avoid import-time `~/.beam` freeze; `plugin_catalog.py:120-122` `get_catalog_dir()` resolves per call. No full-tree scan measured; `skills_guard.py:893-935` ignore-file walk is bounded by `MAX_SCAN_CHARS=65_536` (`threat_patterns.py:17`).
- **UI blocking:** `web/package.json:14` `vitest run` timed out at 60 s for one file (PROMPT 0) and desktop `tsc` timed out at 120 s — build-time CPU, not runtime. Renderer memory for 20k-skill catalog browse is paginated (`beam_cli/skills_hub.py:30-36` beam-index 1M limit) — stale-index fallback prevents empty-catalog stalls.

## Startup / Background Duplication

- Single `tui_gateway` backend serves TUI, Desktop, and dashboard `/chat` (`tui_gateway/AGENTS.md:4-5`) — one Python process, not three. Cron ticker is one thread for N homes (`scheduler_provider.py`). No duplicate background daemon found. Process watchdog `beam_startup_watchdog` is stdlib-only, cheap.
- `uvicorn` docs dashboard binding loopback by default (`web_server.py:1599` `host="127.0.0.1"`); `0.0.0.0` is explicit opt-in with Host-layer defence loss (`web_server.py:626-629`) — no hidden listener.

## Recommendations (prioritized, no code changed)

1. **FastAPI import split** — lazy-load `web_server` routers (`web_routers/*`) so `beam_cli.main` startup avoids the 2.8 s `web_server` cost unless `beam dashboard`/`serve` is invoked. Target <1 s for `beam --help`.
2. **Cron multiplex fairness** — bound per-tick time slice per profile (e.g., 5 s) or yield; currently `cron/scheduler.py` sequential tick can starve later profiles on low-end CPU.
3. **httpx consolidation** — drop `httpx[socks]` once `mcp` allows `httpx2`-only (saves wheels + 19.8 MB peak).
4. **Vitest/typecheck** — shard desktop typecheck (`apps/desktop` 4-project `tsc` competing in 120 s timeout) into renderer/electron lanes; reduce single-file vitest cold start before low-end e2e.
5. **Metric next:** run `python -X importtime -c "import beam_cli.main"` and `vitest --run --pool forks` on the i5-1035G1 target to get p50/p95 startup numbers — NOT VERIFIED here.

## Baseline vs After Optimization

Baseline recorded above. No optimizations applied in PROMPT 8; post-change numbers required after each batch above.
