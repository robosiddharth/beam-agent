# Journey J-006: Session backup/restore & UI preferences persistence

- **Tier:** T1
- **Objectives:** OBJ-002
- **Checks:** CHK-009, CHK-SHAM-001
- **Status:** FAIL (finding F-003)

## Observed Execution
1. `CHK-009` (`pytest tests/beam_cli/test_backup.py tests/beam_cli/test_backup_all_profiles.py -q --tb=short` in `E:\beam-audit-copy`): **FAILED** (exit code 1, 40.1s; 87 passed, 11 skipped, 5 failed, 1 teardown error).
   - All 5 failures + 1 teardown error in `tests/beam_cli/test_backup.py` are Windows-portability test issues:
     - `test_import_skips_profile_dirs_without_config`: host `C:\Users\anushka\.local\bin\valid.bat` collided on PATH and Windows wrapper uses `.bat` rather than `wrapper_dir / "valid"`.
     - `test_board_db_copied_wal_safely`: checks POSIX `"boards/work/kanban.db"` instead of `os.sep`/normalized path.
     - `test_automatic_backup_omits_crc_valid_partial_member` and `test_incomplete_pre_update_backup_does_not_rotate_last_complete`: assert `\n` bytes after Windows text write produced `\r\n`.
     - `test_import_restores_external_to_home_relative_location`: asserts POSIX `st_mode & 0o777 == 0o600` on Windows.
     - `test_aborts_when_source_remains_busy_past_deadline`: `StopIteration` on mocked `time.monotonic` iterator during fixture teardown.
2. `CHK-SHAM-001`: **PASSED** — static sham sweep found no stubs/mocks/swallowed exceptions in `beam_cli/backup.py` or `beam_cli/web_routers/ui_preferences.py`.

## Evidence
- `evidence/logs/CHK-009.log`
- `evidence/inventory/sham-sweep.md`
