# Regression Report

Every previously remediated finding and newly discovered defect was independently re-verified on `E:\hermes-agent-main\hermes-agent-main`:

1. **`F-001` (Missing `wakeonlan` crashing `beam serve`):**
   - Verified `tools/tv/adapters/base.py` guards `import wakeonlan` and raises `RuntimeError` when `wakeonlan is None` and the TV is unreachable (no false `"woken via Wake-on-LAN"` success).
   - Verified `test_backend_boot_invariants.py`, `test_ws_auth_display_ticket.py`, `test_web_server_host_header.py`, `test_web_plugins_catalog.py`, `test_web_server_skills_profiles.py`, `test_web_server_skill_editor.py`: **40 passed**.
2. **`F-002` (Missing optional `aiohttp` in `test_hosted_room_two_gateway_scoped.py`):**
   - Verified `pytest.importorskip("aiohttp")` skips cleanly when `aiohttp` extra is absent.
3. **`F-003` + `home_io_guard` (`tests/beam_cli/test_backup.py`):**
   - Verified Windows portability fixes + `LOCALAPPDATA` isolation inside `_no_real_gateway_service` pass **92 passed, 11 skipped** on the original repo without weakening `HomeIOGuard` and while staying under the 2,876-line `FILE_LINES` cap (`scripts/check --only health`: **0 blocking, 0 advisory**).
4. **Skill Hub Spawn Args (`tests/beam_cli/test_web_server_skills_profiles.py`):**
   - Verified `--category beam` alignment passes.
5. **Observability `_NoOpLoader` Context-Manager Bug (`beam_cli/observability/__init__.py`):**
   - Fixed `_NoOp` to support `__enter__`/`__exit__`/`__aenter__`/`__aexit__`; `test_backend_dir_entries_preconfirmed.py` went from 2 failures -> **4/4 passed**.
6. **Onboarding `portalOverlay` Infinite Recursion (`apps/desktop/src/components/onboarding/index.tsx`):**
   - Fixed `portalOverlay` self-recursion, rebuilt `apps/desktop/dist`, verified live `http://127.0.0.1:8765/` no longer hits `[error-boundary:root]`, and verified Vitest `src/components/onboarding/` + `src/lib/plugin-catalog.test.ts` (**18/18 passed**).
7. **Windows Turn-Report PID Mismatch (`beam_cli/quiet_single_query.py`):**
   - Fixed `write_turn_report` / `read_turn_report` to match `ppid == pid` for Windows `.venv` trampoline shims; restored `timeout=2` in `test_bot_relay_methods.py` (**23/23 passed**).
8. **CI/Installer Nous Asset URLs (`.github/workflows/*`, `tests/install/*`):**
   - Removed all 5 `beam-assets.nousresearch.com` / `hermes-assets.nousresearch.com` defaults; enforced via `test_marketplace_url_policy.py` (**2/2 passed**).
