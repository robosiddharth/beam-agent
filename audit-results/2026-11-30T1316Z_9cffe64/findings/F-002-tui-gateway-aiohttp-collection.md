# F-002: `tests/tui_gateway/test_hosted_room_two_gateway_scoped.py` fails collection without optional `aiohttp` extra

- **Category:** C (Dependencies / Test Hygiene)
- **Severity:** LOW (`P2`, `release_blocker: false`)
- **State:** OPEN (CONFIRMED)
- **Affected Journeys:** J-005
- **Evidence:** EV-CHK-TUI-GW-FAILS

## Root Cause
`tests/tui_gateway/test_hosted_room_two_gateway_scoped.py:12` imports `aiohttp` at module top-level, whereas `aiohttp` is only declared in optional extras (`messaging`, `slack`, `sms`) in `pyproject.toml` and not in core dependencies or `[dependency-groups].dev`.

## Repair Task
- `T-002`: Use `pytest.importorskip("aiohttp")` or include `aiohttp` in `[dependency-groups].dev` so `pytest tests/tui_gateway/` collects cleanly in a `uv sync --locked --dev` environment.
