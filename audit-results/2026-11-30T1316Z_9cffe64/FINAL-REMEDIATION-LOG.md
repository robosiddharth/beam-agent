# Final Remediation Log

| File | Reason for Change |
| --- | --- |
| `tools/tv/adapters/base.py` | Guard optional `wakeonlan` import; raise `RuntimeError` when absent and TV unreachable instead of falsely succeeding |
| `beam_cli/observability/__init__.py` | Implement `_NoOp` sync/async context manager + `__await__`, and fix `__call__` to pass through decorated callables (`@records_delivery`, etc.) instead of swallowing them |
| `beam_cli/_parser.py` | Add missing `--cli` top-level flag required by `beam_cli/kanban_db_dispatch.py:2748` |
| `plugins/platforms/a2a/adapter.py` | Preserve all configured `advertised_toolsets` in `_advertised_skills` when `tools.registry` is partially populated |
| `beam_cli/quiet_single_query.py` | Record `ppid` in `write_turn_report` and accept `ppid == pid` in `read_turn_report` for Windows venv trampoline shims |
| `apps/desktop/src/components/onboarding/index.tsx` | Fix `portalOverlay` infinite self-recursion (`createPortal(overlay, document.body)`), fix 2 ESLint import-order errors, and remove unused `ChevronDown` (`0` ESLint errors) |
| `apps/desktop/src/lib/plugin-catalog.ts` | Update `CATALOG_PICKER_URL` to `/marketplace?kind=plugins&embed=picker` (`200 OK`) and enforce `response.url` hostname check in `lookupFromFeed` to fail closed on off-origin redirects |
| `.github/workflows/desktop-bundle-smoke.yml`, `install-e2e-macos-run.yml`, `install-e2e-windows-run.yml`, `tests/install/macos-desktop-e2e.sh`, `windows-e2e.ps1` | Remove all 5 `beam-assets.nousresearch.com` / `hermes-assets.nousresearch.com` references |
| `tests/beam_cli/test_backup.py` | Fix Windows path/newline/mode/PATH portability and isolate `LOCALAPPDATA` in `_no_real_gateway_service` |
| `tests/beam_cli/test_web_server_skills_profiles.py` | Align `/api/skills/hub/install` spawn assertion with `--category beam` |
| `tests/tui_gateway/test_hosted_room_two_gateway_scoped.py` | Guard optional `aiohttp` import with `pytest.importorskip("aiohttp")` |
| `tests/beam_cli/test_marketplace_url_policy.py` | Repository-level test enforcing strict `https://hermes-agent.nousresearch.com`-only Nous/Hermes URL isolation |
| `apps/desktop/electron/hub-iframe-policy.ts`, `main.ts`, `window-open-policy.test.ts` | Remove unapproved `https://nousresearch.github.io` (`BEAM_HUB_FALLBACK_ORIGIN`) |
| `apps/desktop/src/app/capabilities/skills/embedded-hub-picker.tsx` | Update `HUB_PICKER_URL` to `/marketplace?kind=skills&embed=picker` (`200 OK`) |
| `apps/desktop/electron/git-worktree-ops.test.ts` | Set `GIT_CEILING_DIRECTORIES = os.tmpdir()` to isolate from ancestor `C:\Users\anushka\.git` |
| `tests/install/e2e-assets/window-input.cjs` | Support `globalThis.beamDesktop \|\| globalThis.hermesDesktop` zoom bridge |
| `apps/desktop/electron/updater/checkout-source.test.ts` | Register both `/repos/Beam/beam-agent/...` and lowercase `/repos/beam/beam-agent/...` |
| `apps/desktop/scripts/local-pack-publish.test.mjs` | Restore `'beam/beam-agent'` fixture repository (`4/4` PASS) |
| `locales/_keys.desktop.json` | Regenerate via `npm run i18n:keys` (`i18n-keys.test.mjs` PASS) |
| `apps/desktop/src/store/plugin-catalog-install.test.ts` | Set `$gatewayState` to `'open'` and mock `requestGatewayForProfile` `-32601` in legacy fallback test (`6/6` PASS in 58ms) |
| `tests/plugins/memory/test_byterover_multiplex_child_env.py`, `test_chronos_verify.py`, `test_google_meet_plugin.py`, `image_gen/test_openrouter_compat_provider.py`, `test_kanban_dashboard_plugin.py`, `test_teams_pipeline_plugin.py`, `test_telegram_update_admission.py`, `test_transform_tool_result_hook.py` | Fix Windows path/command portability, restore corrupted `"docs/"` test URLs, isolate `GIT_CEILING_DIRECTORIES`, set `anyio_backend="asyncio"`, flush `done_callback` (`asyncio.sleep(0)`), and bypass remote-tool disclosure gate for dummy hook test tools |
