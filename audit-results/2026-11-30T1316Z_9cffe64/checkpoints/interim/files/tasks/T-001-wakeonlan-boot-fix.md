# T-001: Guard `wakeonlan` import in `tools/tv/adapters/base.py`

- **Type:** IMPLEMENT
- **Wave:** 1
- **Finding:** F-001
- **Depends On:** None

## Plan
1. Make `wakeonlan` an optional/lazy import in `tools/tv/adapters/base.py` (raising a clear `RuntimeError` only if WoL magic packet sending is invoked without `wakeonlan` installed), OR declare `wakeonlan` in `pyproject.toml`.
2. Re-run `CHK-002` and `CHK-006` in `E:\beam-audit-copy` and verify all FastAPI `web_server` boot and skills/plugins tests pass.

## Copyable Implementation Request
```text
Implement T-001 (F-001): Guard `import wakeonlan` in `tools/tv/adapters/base.py` as an optional/lazy import (or declare `wakeonlan` in `pyproject.toml` + `uv.lock`) so `beam_cli.web_server` and `beam serve` boot cleanly in a `uv sync --locked` environment. Re-run `tests/beam_cli/test_backend_boot_invariants.py` and `tests/beam_cli/test_web_plugins_catalog.py`. Report only `candidate_complete`.
```

