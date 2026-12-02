# Journey J-001: Desktop boot & backend health connection

- **Tier:** T1
- **Objectives:** OBJ-001
- **Checks:** CHK-002, CHK-004, CHK-SHAM-001
- **Status:** FAIL (finding F-001)

## Observed Execution
1. `CHK-004` (`npm.cmd run build` in `E:\beam-audit-copy\apps\desktop`): **PASSED** (exit code 0, 402.4s). Renderer, Electron main (`electron-main.mjs`), and preloads built cleanly.
2. `CHK-002` (`pytest tests/beam_cli/test_backend_boot_invariants.py -v` in `E:\beam-audit-copy`): **FAILED** (exit code 1, 168.5s; 1 passed, 2 failed).
   - `test_warm_backend_modules_loads_all_heavy_modules` PASSED.
   - `test_route_precedence_preserved_and_plugin_fallback_before_spa` FAILED: `beam_cli/web_server.py:1013` imports `beam_cli/web_routers/tv.py:19` -> `tools/tv/__init__.py` -> `tools/tv/adapters/base.py:12` (`import wakeonlan`), raising `ModuleNotFoundError: No module named 'wakeonlan'`.
   - `test_e2e_serve_ready_then_ws_gateway_ready_is_fast` FAILED: `beam_cli.main serve --port 0` crashed before emitting `BEAM_BACKEND_READY`.
   - Verified in `pyproject.toml`: `wakeonlan` is not declared in `[project].dependencies` or `[project.optional-dependencies]`, so any clean `uv sync --locked` installation crashes on `beam serve` startup.
3. `CHK-SHAM-001`: **PASSED** — static sham sweep found no stubs/mocks/swallowed exceptions in `apps/desktop/electron/main.ts` or `beam_cli/web_server_boot.py`.

## Evidence
- `evidence/logs/CHK-002-2.log`
- `evidence/logs/CHK-004.log`
- `evidence/inventory/sham-sweep.md`
