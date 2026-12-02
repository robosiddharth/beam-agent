# F-001: `beam serve` / FastAPI `web_server` crashes on clean `uv sync --locked` due to unguarded `import wakeonlan`

- **Category:** F (Operational / Boot Reliability)
- **Severity:** CRITICAL (`P0`, `release_blocker: true`)
- **State:** OPEN (CONFIRMED)
- **Affected Journeys:** J-001, J-003
- **Evidence:** EV-CHK-002, EV-CHK-006

## Root Cause
`beam_cli/web_server.py:1013` eagerly imports `beam_cli/web_routers/tv.py:19`, which imports `tools/tv/__init__.py` -> `tools/tv/adapters/__init__.py` -> `tools/tv/adapters/android_tv.py` -> `tools/tv/adapters/base.py:12` (`import wakeonlan`).
However, `wakeonlan` is not declared in `pyproject.toml` (`[project].dependencies` or `[project.optional-dependencies]`). As a result, any clean `uv sync --locked` environment raises `ModuleNotFoundError: No module named 'wakeonlan'` when importing `beam_cli.web_server` or starting `beam serve`.

## Repair Task
- `T-001`: Guard `wakeonlan` import in `tools/tv/adapters/base.py` (lazy/optional import with graceful error when WoL is invoked, or declare `wakeonlan` in `pyproject.toml` + `uv.lock`) and verify `CHK-002` and `CHK-006`.
