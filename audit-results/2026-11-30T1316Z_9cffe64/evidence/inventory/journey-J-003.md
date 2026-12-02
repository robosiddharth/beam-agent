# Journey J-003: Skills/Plugins catalog lookup, lock & update-all

- **Tier:** T1
- **Objectives:** OBJ-001, OBJ-003
- **Checks:** CHK-006, CHK-SHAM-001
- **Status:** FAIL (blocked by finding F-001)

## Observed Execution
1. `CHK-006` (`pytest tests/beam_cli/test_web_plugins_catalog.py tests/beam_cli/test_web_server_skills_profiles.py tests/beam_cli/test_web_server_skill_editor.py tests/plugins/test_plugin_loader.py -q --tb=short` in `E:\beam-audit-copy`): **FAILED** (exit code 1, 70.4s; 3 passed, 24 errors).
   - `tests/plugins/test_plugin_loader.py` tests passed (3 passed).
   - All 24 FastAPI web server fixture tests in `test_web_plugins_catalog.py`, `test_web_server_skills_profiles.py`, and `test_web_server_skill_editor.py` errored during setup when importing `beam_cli.web_server` (`ModuleNotFoundError: No module named 'wakeonlan'` via `beam_cli/web_routers/tv.py` -> `tools/tv/adapters/base.py:12`).
2. `CHK-SHAM-001`: **PASSED** — static sham sweep found no stubs/mocks/swallowed exceptions in `tools/skills_hub.py`, `beam_cli/web_routers/plugins.py`, or `beam_cli/web_routers/skills.py`.

## Evidence
- `evidence/logs/CHK-006.log`
- `evidence/inventory/sham-sweep.md`
