# Remaining Blockers

- **Audit Run ID:** `2026-11-30T1316Z_9cffe64`

## 1. Environment & Platform Blockers
1. **Electron Playwright E2E (`apps/desktop/e2e/`, 32 specs):**
   - **Status:** **BLOCKED** (`0/32` executed).
   - **Cause:** `electronApplication.firstWindow()` times out after `30000ms` in this non-interactive Windows session (`electron.exe` stays alive after GPU/install-stamp init without opening a `BrowserWindow`). Requires an interactive desktop session or CI GUI runner (`xvfb-run` on Linux / interactive Windows/macOS runner).
2. **`python-telegram-bot` Version Mismatch in Local `.venv`:**
   - **Status:** **RESOLVED** — `uv sync --locked --extra telegram --group dev` installed `python-telegram-bot==22.8` and `pytest==9.1.1`; `tests/plugins/test_telegram_update_admission.py` now passes (`93 passed` + `1/1` after `await asyncio.sleep(0)` for `done_callback` flush).
3. **Linux-Only Tests Run on Windows:**
   - **Status:** **PLATFORM-BLOCKED / FAILING ON WINDOWS** (`14` failures + `1` error in `tests/beam_state/`, `5` Windows-specific failures in `tests/cron/`).
   - **Cause:** `os.makedev` / `os.getuid` missing on Windows, `WinError 1314` symlink privilege not held, `/proc/locks` and `/mnt/host` POSIX mount assumptions, and `website/scripts/extract-automation-blueprints.py` absent from repo.

## 2. Incomplete Full-Suite Coverage
1. **Python Suites Not Yet Run to 100%:**
   - `tests/tui_gateway/` (`~251` of `282` files remaining).
   - `tests/beam_cli/` (`~1,513` of `1,523` files remaining).
   - `tests/agent/` (`939` of `940` files remaining).
   - Smaller directories (`tests/gateway/`, `tests/skills/`, `tests/tools/`, `tests/providers/`, `tests/e2e/`, etc.).
2. **Desktop UI & Electron Vitest:**
   - Full `1,240`-file UI Vitest suite (`--project ui`) was not run to completion; `src/store/plugin-catalog-install.test.ts` had 1 pre-existing timeout (`15000ms`) waiting for `BACKEND_BOOT_WAIT_TIMEOUT_MS` when `$gatewayState` is closed (`5/6` passed).
   - `vitest --project electron`: `29/30` files in `electron/updater/` + targeted fixed files passed (`231 passed, 33 skipped`); `checkout-source.test.ts` canary still fails closed with `"Invalid channel archive authority"` because `beam_cli/source_releases.py:16` has `_PUBLIC_BASE = ""` (R2 `release-signing` environment is unprovisioned in this fork); full `electron/` + `scripts/` run requires a non-contended CI runner.

## 3. External Service Limitations
1. **Plugins JSON Fallback Redirect (`https://hermes-agent.nousresearch.com/docs/api/plugins.json`):**
   - Server-side `301` redirects to `https://nousresearch.github.io/hermes-agent/docs/api/plugins.json`.
   - `apps/desktop/src/lib/plugin-catalog.ts` now enforces strict hostname matching on `response.url` so `lookupFromFeed` fails closed (`unavailable`) on cross-origin redirects rather than accepting unapproved `nousresearch.github.io` responses. Primary resolution via backend `plugins.catalog.lookup` RPC (local `plugin-catalog/` YAML) works offline without external redirects.
