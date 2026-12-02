# F-003: `tests/beam_cli/test_backup.py` has 5 Windows-portability failures and 1 teardown `StopIteration` error

- **Category:** B (Cross-platform Compatibility)
- **Severity:** MEDIUM (`P1`, `release_blocker: false`)
- **State:** OPEN (CONFIRMED)
- **Affected Journeys:** J-006
- **Evidence:** EV-CHK-009

## Root Cause
In `tests/beam_cli/test_backup.py` on Windows:
1. `test_import_skips_profile_dirs_without_config` collides with host `C:\Users\anushka\.local\bin\valid.bat` on `PATH` and checks POSIX `wrapper_dir / "valid"` instead of `.bat`/`.cmd` on Windows.
2. `test_board_db_copied_wal_safely` asserts `s.endswith("boards/work/kanban.db")` with forward slashes on Windows paths.
3. `test_automatic_backup_omits_crc_valid_partial_member` and `test_incomplete_pre_update_backup_does_not_rotate_last_complete` assert `b"model: test\n"` when Windows text write produced `\r\n`.
4. `test_import_restores_external_to_home_relative_location` asserts POSIX `st_mode & 0o777 == 0o600` on Windows.
5. `test_aborts_when_source_remains_busy_past_deadline` raises `StopIteration` at teardown from a finite `time.monotonic` mock iterator.

## Repair Task
- `T-003`: Make `tests/beam_cli/test_backup.py` assertions Windows-portable and use an unbounded/safe monotonic clock mock.
