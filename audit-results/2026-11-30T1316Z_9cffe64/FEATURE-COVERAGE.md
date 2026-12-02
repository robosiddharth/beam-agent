# Feature Coverage Report

| Feature | Implementation | UI / Entry Point | Verification Status | Notes |
| --- | --- | --- | --- | --- |
| Desktop Shell & Boot | `apps/desktop/electron/main.ts`, `beam_cli/web_server_boot.py` | Electron window / `beam serve` | **PARTIAL** | `beam serve` & `test_backend_boot_invariants.py` PASS; renderer `portalOverlay` crash fixed & rebuilt; Electron `firstWindow()` blocked in non-interactive session |
| Onboarding Wizard | `apps/desktop/src/components/onboarding/index.tsx` | First-run overlay | **VERIFIED (Unit + Browser Shell)** | Fixed P0 `portalOverlay` infinite recursion; Vitest `onboarding/` + `plugin-catalog` (18/18) PASS |
| Cron Scheduler & Catch-up | `cron/scheduler.py`, `beam_cli/web_routers/cron.py` | Schedules rail (`#/cron`) | **VERIFIED (Backend)** | 222/222 cron tests PASS; `GET /api/cron/jobs` -> 200 |
| Skills & Plugins Marketplace | `beam_cli/skills_hub.py`, `plugins_auto_update.py`, `apps/desktop/src/lib/plugin-catalog.ts` | Library rail (`#/capabilities`) | **PARTIAL** | `GET /api/skills` & `/api/dashboard/plugins/catalog` -> 200; `hermes-agent.nousresearch.com/docs/plugins` -> 200; `/docs/skills?embed=picker` -> 404 |
| Subagent Delegation Routing | `agent/delegation_registry.py`, `beam_cli/web_routers/delegation.py` | Settings -> Delegation | **VERIFIED (Backend)** | 13/13 delegation tests PASS; `GET /api/delegation/routing` -> 200 |
| Multi-Bot Group Rooms & Bot Relay | `tui_gateway/groups_methods.py`, `hosted_room_service.py`, `methods_bot_relay.py` | Bots tab / Hosted rooms | **VERIFIED (Targeted)** | 83/83 group/hosted room tests PASS; 23/23 `test_bot_relay_methods.py` PASS after `quiet_single_query.py` Windows `ppid` fix |
| Session Backup & Restore | `beam_cli/backup.py`, `backup_sqlite.py` | `beam backup` / `beam import` | **VERIFIED** | 92 passed, 11 skipped on original repo with `LOCALAPPDATA` isolation |
| Remote Backend Path Completion | `tui_gateway/methods_complete.py`, `beam_cli/observability/__init__.py` | Composer `@` / path completion | **VERIFIED** | Fixed `_NoOp` context manager protocol; 4/4 `test_backend_dir_entries_preconfirmed.py` PASS |
| Smart TV Wake-on-LAN | `tools/tv/adapters/base.py`, `beam_cli/web_routers/tv.py` | `/api/tv/*` | **VERIFIED (Optional Guard)** | Optional `wakeonlan` guarded; raises clear `RuntimeError` when absent and TV unreachable |
| UI Preferences & Sessions | `beam_cli/web_routers/ui_preferences.py`, `sessions.py` | Settings / Runs | **VERIFIED (API Read)** | `GET /api/ui-preferences` & `GET /api/sessions` -> 200; `PUT`/`POST` -> 405 |
| Security Boundaries | `web_server.py`, `archive_safe.py`, `urllib_security.py`, `shell_exec_security.py` | HTTP/WS/Tool layers | **VERIFIED (Targeted)** | 28/28 security tests + auth/host-header tests PASS |
