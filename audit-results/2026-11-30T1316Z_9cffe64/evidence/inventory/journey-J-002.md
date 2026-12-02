# Journey J-002: Cron job creation, catch-up & active run cancellation

- **Tier:** T1
- **Objectives:** OBJ-001, OBJ-002
- **Checks:** CHK-005, CHK-SHAM-001
- **Status:** PASS

## Observed Execution
1. `CHK-005` (`pytest tests/cron/test_jobs.py tests/cron/test_scheduler.py tests/cron/test_catchup_policy.py tests/cron/test_misfire_catchup.py -q --tb=short` in `E:\beam-audit-copy`): **PASSED** (exit code 0, 120.2s; 222 passed).
   - Note: `Pytest` emitted a non-fatal `RuntimeWarning: coroutine '_standalone_send.<locals>._send' was never awaited` during GC teardown.
   - Note: FastAPI `/api/cron/jobs/.../cancel` HTTP route shares the `beam_cli.web_server` startup dependency on `wakeonlan` (tracked under `F-001`), while the underlying cron scheduler, job store, catch-up policy, and misfire catch-up logic passed all 222 tests.
2. `CHK-SHAM-001`: **PASSED** — static sham sweep found no stubs/mocks/swallowed exceptions in `cron/scheduler.py` or `beam_cli/web_routers/cron.py`.

## Evidence
- `evidence/logs/CHK-005.log`
- `evidence/inventory/sham-sweep.md`
