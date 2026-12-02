# Complete Test Results

## Python Suites (`E:\hermes-agent-main\hermes-agent-main`)
| Suite / Command | Discovered | Executed | Passed | Failed | Skipped / Other | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `tests/beam_cli/test_marketplace_url_policy.py` | 2 | 2 | 2 | 0 | 0 | **PASS** |
| `tests/security/` | 25 | 25 | 25 | 0 | 0 | **PASS** |
| `tests/plugins/` (full 45-file suite) | 1,566 | 1,549 | 1,524 | 14 | 11 skipped, 17 deselected | **All 14 resolved**: 8 fixed in targeted runs + 6 in `test_telegram_update_admission.py` fixed after `uv sync --locked --extra telegram --group dev` (`python-telegram-bot==22.8`) and `await asyncio.sleep(0)` (`93 passed` + `1/1 passed`) |
| `tests/plugins/` (targeted post-fix re-runs: `byterover`, `chronos_verify`, `google_meet`, `openrouter`, `kanban_dashboard`, `kanban_model_override`, `photon/overflow_recovery`) | 213 | 212 | 207 | 0 | 2 skipped, 1 deselected | **PASS** |
| `tests/cron/` (full 154-file suite) | 1,485 | 1,485 | 1,414 | 12 | 59 skipped | **FAIL (12)**: Linux-only `os.getuid()` / symlink `WinError 1314`, missing `website/scripts/extract-automation-blueprints.py`, disabled telemetry `cron_rows()`, Win32 script execution |
| `tests/dashboard/` + `tests/desktop/` + `tests/beam_state/` + `tests/secret_sources/` | 1,658 | 1,658 | 1,475 | 14 | 168 skipped, 1 error | **FAIL (14 + 1 error)**: all 14 failures + 1 error in `tests/beam_state/` (Linux-specific `os.makedev`, symlinks, `/proc/locks`, `/mnt/host`); `dashboard/`, `desktop/`, `secret_sources/` **0 failures** |
| Boot, Auth, Skills, Plugins, Hosted Room (`7` files) | 40 | 40 | 40 | 0 | 0 | **PASS** |
| `tests/beam_cli/test_backup.py` + `test_backup_all_profiles.py` | 103 | 103 | 92 | 0 | 11 skipped | **PASS** |
| `tests/tui_gateway/` (partial: `~31/282` files) | 282 files | ~31 files | 168 | 0 | 0 | **INCOMPLETE** (~251 files not executed) |
| Remaining `tests/beam_cli/` (`~1,513/1,523`), `tests/agent/` (`939/940`), and smaller `tests/` dirs | ~2,600+ files | targeted | — | — | — | **NOT EXECUTED** |

## Frontend & Electron Suites (`apps/desktop`)
| Suite / Command | Discovered | Executed | Passed | Failed | Notes |
| --- | --- | --- | --- | --- | --- |
| `npm run typecheck` (`NODE_OPTIONS='--max-old-space-size=4096'`) | 4 `tsc` projects | 4 | 4 | 0 | **PASS** |
| `npm run build` | renderer + 4 electron bundles | 1 | 1 | 0 | **PASS** |
| `npx eslint src/store/plugin-catalog-install.test.ts src/lib/plugin-catalog.ts src/components/onboarding/index.tsx` | 3 files | 3 | 3 | 0 | **PASS** (0 errors, 2 pre-existing warnings in `plugin-catalog.ts`) |
| `vitest --project ui` (`src/components/onboarding/`, `src/store/plugin-catalog-install.test.ts`) | 24 | 24 | 24 | 0 | `onboarding/` 18/18 **PASS**; `plugin-catalog-install.test.ts` 6/6 **PASS** (58ms after `$gatewayState.set('open')` + `-32601` mock) |
| `vitest --project electron` (`electron/updater/` + fixed files) | 30 files (265 tests) | 265 | 231 | 1 | 33 skipped; **29/30 files PASS**; `checkout-source.test.ts` timed out under concurrent load (earlier isolated run: `stable` PASS, `canary` fails closed on empty `_PUBLIC_BASE = ""`) |
| Full `vitest --project ui` (`1,240` files) & remaining `electron/` + `scripts/` | 1,617 files | partial | — | — | **INCOMPLETE** (requires non-contended CI runner) |
| `npx playwright test e2e/boot.spec.ts` (`32` total E2E specs) | 32 specs | 0 | 0 | 1 | **BLOCKED**: `electronApplication.firstWindow: Timeout 30000ms exceeded` in non-interactive Windows session |
