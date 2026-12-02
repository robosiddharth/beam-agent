# Workflow Coverage Report

| Workflow ID | Journey / Workflow | End-to-End Verification | Outcome |
| --- | --- | --- | --- |
| `J-001` | Desktop boot & backend health connection | `test_backend_boot_invariants.py` + `beam dashboard` live SPA + `vite build` | **BACKEND PASS / ELECTRON IPC BLOCKED** (`firstWindow` 30s timeout in non-interactive session) |
| `J-002` | Cron job creation, catch-up & active run cancellation | `tests/cron/` (222 passed) + `GET /api/cron/jobs` (200) | **BACKEND PASS / UI NOT TRAVERSED** |
| `J-003` | Skills/Plugins catalog lookup, lock & update-all | `test_web_plugins_catalog.py`, `test_web_server_skills_profiles.py`, `test_web_server_skill_editor.py`, `test_plugin_loader.py` + live `/api/skills`, `/api/dashboard/plugins/catalog` (200) | **BACKEND PASS** (Note: remote `/docs/skills?embed=picker` returned 404) |
| `J-004` | Subagent delegation backend routing & fail-closed validation | `test_sequential_deadline_delegate_exempt.py` + `test_delegation_session_lifecycle.py` (13 passed) + `GET /api/delegation/routing` (200) | **BACKEND PASS** |
| `J-005` | Multi-bot group room coordination & hosted room RPCs | `CHK-008` (83 passed) + `test_bot_relay_methods.py` (23 passed) + `importorskip("aiohttp")` | **BACKEND PASS** |
| `J-006` | Session backup/restore & UI preferences persistence | `tests/beam_cli/test_backup*.py` (92 passed, 11 skipped) + `GET /api/ui-preferences` (200) | **BACKEND PASS** |
| `W-007` *(Expanded)* | Remote backend `@` directory completion | `test_backend_dir_entries_preconfirmed.py` (4 passed after `_NoOp` fix) | **PASS** |
| `W-008` *(Expanded)* | Nous/Hermes URL policy & offline startup independence | `test_marketplace_url_policy.py` (2 passed) | **PASS** |
