# T-002: Guard `aiohttp` import in `tests/tui_gateway/test_hosted_room_two_gateway_scoped.py`

- **Type:** IMPLEMENT
- **Wave:** 2
- **Finding:** F-002
- **Depends On:** None

## Plan
1. Replace top-level `from aiohttp import ...` in `tests/tui_gateway/test_hosted_room_two_gateway_scoped.py` with `pytest.importorskip("aiohttp")` (or declare `aiohttp` in `[dependency-groups].dev`).
2. Verify `pytest --collect-only tests/tui_gateway/test_hosted_room_two_gateway_scoped.py` succeeds without `ModuleNotFoundError`.

## Copyable Implementation Request
```text
Implement T-002 (F-002): Replace top-level `aiohttp` imports in `tests/tui_gateway/test_hosted_room_two_gateway_scoped.py` with `pytest.importorskip("aiohttp")` (or add `aiohttp` to `[dependency-groups].dev`) so `pytest tests/tui_gateway/` collects cleanly under `uv sync --locked --dev`. Report only `candidate_complete`.
```

