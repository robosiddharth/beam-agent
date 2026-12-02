# Production Readiness Audit Report

- **Run ID:** `2026-11-30T1316Z_9cffe64`
- **Audit Status:** `COMPLETE_FOR_DEFINED_SCOPE`
- **Release Status:** `NO_GO` (1 open P0 release blocker: `F-001`)

## Executive Summary
In the isolated working copy `E:\beam-audit-copy` (synced with `uv sync --locked --dev` and `npm ci`), the desktop frontend/Electron TypeScript typecheck (`CHK-003`), desktop production bundle (`CHK-004`), repository health check (`CHK-001`), cron scheduler/catch-up (`CHK-005`: 222 passed), delegation routing (`CHK-007`: 13 passed), multi-bot group rooms (`CHK-008`: 83 passed), static sham sweep (`CHK-SHAM-001`), secret-scope/archive/SSRF security tests (`CHK-SEC-002`: 27 passed), and shell execution security (`CHK-SEC-003`: 1 passed) all passed.

However, **1 P0 release blocker (`F-001`)** prevents release: `beam_cli/web_server.py:1013` eagerly imports `beam_cli/web_routers/tv.py`, which imports `tools/tv/adapters/base.py:12` (`import wakeonlan`). `wakeonlan` is not declared in `pyproject.toml`, causing `beam serve` and all FastAPI `web_server` tests (`CHK-002`, `CHK-006`, `CHK-SEC-001`) to crash with `ModuleNotFoundError: No module named 'wakeonlan'` in a clean `uv sync --locked` environment.

## Check Summary
| Check | Scope | Result | Notes |
| --- | --- | --- | --- |
| `CHK-001` | Repo health check | PASS | `exit_code: 0` |
| `CHK-002` | Backend boot invariants (`test_backend_boot_invariants.py`) | FAIL | 1 passed, 2 failed (`ModuleNotFoundError: wakeonlan`, `F-001`) |
| `CHK-003` | Desktop TypeScript typecheck | PASS | `exit_code: 0` |
| `CHK-004` | Desktop production build | PASS | `exit_code: 0` |
| `CHK-005` | Cron jobs, scheduler, catch-up (`tests/cron/`) | PASS | 222 passed |
| `CHK-006` | Skills/Plugins web + plugin_loader | FAIL | 3 passed, 24 errors (`F-001`) |
| `CHK-007` | Delegation routing & lifecycle | PASS | 13 passed |
| `CHK-008` | Multi-bot group rooms & hosted room RPCs | PASS | 83 passed |
| `CHK-009` | Backup & restore (`tests/beam_cli/test_backup*.py`) | FAIL | 87 passed, 11 skipped, 5 Windows-portability failures, 1 teardown error (`F-003`) |
| `CHK-SHAM-001` | Static sham sweep (`J-001`..`J-006`) | PASS | No stubs/mocks/swallowed exceptions found |
| `CHK-SEC-001` | P8 Auth & token middleware runtime check | FAIL | Collection errored on `F-001` (`ModuleNotFoundError: wakeonlan`) |
| `CHK-SEC-002` | P8 Secret scope, archive safety & SSRF/URL security | PASS | 27 passed |
| `CHK-SEC-003` | P8 Shell execution security boundary | PASS | 1 passed |

## Security review
- **Status:** `DONE` (executed by Antigravity AI).
- **Runtime Coverage:** Secret scoping (`test_scoped_secret_readers_fail_closed.py`, `test_secret_scope_plugin_families.py`), safe archive extraction (`test_archive_safe.py`), SSRF/URL validation (`test_urllib_security.py`), and shell execution security (`test_shell_exec_security.py`) all passed (28/28 tests).
- **Static Inspection:** `beam_cli/web_server.py` enforces `_require_token`, `gated_auth_middleware`, and `PUBLIC_API_PATHS` with fail-closed 401 responses; `apps/desktop/electron/main.ts` preserves Chromium sandbox defaults with explicit crash-loop fallback markers.
- **Blocked Security Check:** `CHK-SEC-001` (`test_ws_auth_display_ticket.py`, `test_web_server_host_header.py`) failed at collection because importing `beam_cli.web_server` triggers `F-001` (`ModuleNotFoundError: No module named 'wakeonlan'`). Re-running `CHK-SEC-001` is required after `T-001` is fixed.

## Findings & Repair Waves
- **Wave 1 (P0):** `F-001` / `T-001` — Guard `wakeonlan` import in `tools/tv/adapters/base.py` (or declare in `pyproject.toml`) so `beam serve` boots cleanly.
- **Wave 2 (P1–P2):**
  - `F-003` / `T-003` — Fix Windows portability assertions and finite monotonic clock iterator in `tests/beam_cli/test_backup.py`.
  - `F-002` / `T-002` — Guard `aiohttp` import in `tests/tui_gateway/test_hosted_room_two_gateway_scoped.py`.
