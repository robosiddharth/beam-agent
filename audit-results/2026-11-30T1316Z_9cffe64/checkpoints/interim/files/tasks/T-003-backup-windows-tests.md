# T-003: Fix Windows portability in `tests/beam_cli/test_backup.py`

- **Type:** IMPLEMENT
- **Wave:** 2
- **Finding:** F-003
- **Depends On:** None

## Plan
1. Normalize path separators, newline handling (`newline="\n"` or `.replace(b"\r\n", b"\n")`), POSIX `0o600` skip on `sys.platform == "win32"`, isolated `PATH` / `.bat` check, and unbounded monotonic mock in `tests/beam_cli/test_backup.py`.
2. Re-run `CHK-009` and verify 0 failures / 0 errors.

## Copyable Implementation Request
```text
Implement T-003 (F-003): Fix Windows-portability test assertions (path separators, `\r\n` vs `\n`, POSIX `0o600` permission check, isolated `PATH`/`.bat` wrapper check) and replace the finite `time.monotonic` mock iterator in `tests/beam_cli/test_backup.py`. Re-run `pytest tests/beam_cli/test_backup.py tests/beam_cli/test_backup_all_profiles.py`. Report only `candidate_complete`.
```

