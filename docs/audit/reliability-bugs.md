# Beam — Reliability and Bug Audit

> PROMPT 4 deliverable. Principal Python/TS/Electron debugging pass. Evidence only, `file:line` actually opened. No code modified.

## Summary

Baseline environment: `E:/hermes-agent-main/hermes-agent-main`, branch `main`, HEAD `435d268a`. Python 3.12.10 (`.venv`), Node v24.14.1, npm 11.11.0. 6440 git status entries; 6324 files changed vs HEAD (`git diff --stat HEAD --shortstat`).

Commands actually executed (PROMPT 0): `pytest -q tests/test_beam_constants.py` → 3 failed / 43 passed / 6 skipped; `ruff check beam_constants.py run_agent.py cli.py` → PLW0127; `npx tsc -b . --noEmit` in `web/` → exit 2 (1 error); `npx tsc -p . --noEmit` in `apps/desktop/` → 120s timeout; `npx vitest run src/components/AuthWidget.test.tsx` → 60s timeout.

## Findings

### R1 — Web typecheck broken: stale Hermes shared export

- **ID:** R1
- **Location:** `web/src/lib/gatewayClient.ts:18` (`buildHermesWebSocketUrl`); `web/package.json:18-19` (`@beam/shared`, `@hermes/shared` both `file:../apps/shared`)
- **Reproduction:** `cd web; npx tsc -b . --noEmit` → `src/lib/gatewayClient.ts(18,3): error TS2724: '"@hermes/shared"' has no exported member named 'buildHermesWebSocketUrl'. Did you mean 'buildBeamWebSocketUrl'?` exit 2.
- **Root cause:** Hermes→Beam rename migrated the shared export to `buildBeamWebSocketUrl` but `gatewayClient.ts` still imports the old name from the legacy `@hermes/shared` alias. Two aliases point to same package.
- **Impact:** `npm run check` (`web/package.json:15` typecheck+test+lint) fails; `web` build blocked.
- **Severity:** High (build break)
- **Fix:** import `buildBeamWebSocketUrl` from `@beam/shared` (`web/src/lib/gatewayClient.ts:16-22`); remove `@hermes/shared` from `web/package.json:19`; update `apps/shared` barrel + `scripts/gen_gateway_contracts.py` if generated.
- **Verification:** Executed — reproduced. Not fixed.

### R2 — `tests/test_beam_constants.py` 3 failures on Windows

- **ID:** R2
- **Location:** `tests/test_beam_constants.py` (failures: `TestGetDefaultBeamRoot::test_zero_fallback_to_beam_home`, `TestGetBeamDir::test_neither_exists_returns_new`, `TestGetBeamDir::test_legacy_is_file_treated_as_content` at `tests/test_beam_constants.py:554` — `AssertionError: WindowsPath('.../beam/cache/images') == WindowsPath('.../image_cache')`)
- **Reproduction:** `.\.venv\Scripts\python.exe -m pytest -q tests/test_beam_constants.py` → `3 failed, 43 passed, 6 skipped in 4.88s`.
- **Root cause:** `get_beam_dir` legacy fallback / zero-fallback-to-`BEAM_HOME` returns new `beam/cache/images` path instead of legacy sentinel path on Windows temp paths. `beam_constants.get_beam_dir` / `get_beam_home` profile-home resolution diverges from test expectation.
- **Impact:** profile/cache path contract broken on Windows; long-running sessions may write cache to wrong home.
- **Severity:** Medium (Windows correctness)
- **Fix:** fix `beam_constants.py` legacy detection (file-treated-as-dir + neither-exists) to honor test contract; do not edit test only.
- **Verification:** Executed — reproduced.

### R3 — Ruff PLW0127 self-assignment in `beam_constants.py`

- **ID:** R3
- **Location:** `beam_constants.py:19` (`_BEAM_HOME_OVERRIDE = _BEAM_HOME_OVERRIDE`), `beam_constants.py:46-48` (`set_beam_home_override = set_beam_home_override` etc.)
- **Reproduction:** `.\.venv\Scripts\python.exe -m ruff check beam_constants.py run_agent.py cli.py` → 4× PLW0127.
- **Root cause:** no-op re-export shims intended as late-binding seams but trigger self-assignment lint.
- **Impact:** `python scripts/check` (`scripts/check:1-16` ruff+health ratchet) fails lint lane.
- **Severity:** Low (lint)
- **Fix:** use `__all__` / `del` pattern or `# noqa: PLW0127` with justification, or `from ... import ... as ...`; keep seam behavior.
- **Verification:** Executed — reproduced.

### R4 — Desktop typecheck times out (18k-line monolith)

- **ID:** R4
- **Location:** `apps/desktop/electron/main.ts` (BrowserWindow at `15062`, many `new BrowserWindow` at `7663,13762,13867,13980,14097,14615,14889,15772`); `apps/desktop/package.json:56` typecheck runs `tsc -p . --noEmit && tsc -p tsconfig.electron.json --noEmit && tsc -p tsconfig.e2e.json --noEmit`
- **Reproduction:** `cd apps/desktop; npx tsc -p . --noEmit` → 120s timeout, no output.
- **Root cause:** single `main.ts` monolith (>18k lines, per grep hits to `18523`) + 4 project typechecks in one script.
- **Impact:** Electron type safety not verified in CI locally; regressions hide.
- **Severity:** Medium (reliability)
- **Fix:** split `main.ts` by concern (window creation, IPC, backend-child, updater) per `AGENTS.md` facade+siblings rule; run `tsc --build` incremental; split `typecheck` into renderer/electron/e2e lanes.
- **Verification:** Executed — timeout, NOT VERIFIED (no pass/fail claim).

### R5 — Vitest single-file run times out

- **ID:** R5
- **Location:** `web/src/components/AuthWidget.test.tsx`; `web/package.json:14` `test: vitest run`
- **Reproduction:** `npx vitest run src/components/AuthWidget.test.tsx` → 60s timeout, no output. `--list` flag also invalid (`CACError: Unknown option '--list'`).
- **Root cause:** heavy React 19 + Vite 8 + plugin tree (`web/package.json:36-58`, `@beam/shared`+`@hermes/shared` dual alias) cold start exceeds baseline timeout.
- **Impact:** frontend tests not executable in audit environment; CI risk unknown.
- **Severity:** Low (observability)
- **Fix:** pre-bundled `vitest` config isolate; run with `--pool forks --poolOptions.forks.isolate` tuning; measure with single file after `vite optimize`; document correct list command (`vitest list`).
- **Verification:** Executed — timeout, NOT VERIFIED.

### R6 — Python version mismatch: venv 3.12 vs 3.14-only deps

- **ID:** R6
- **Location:** `pyproject.toml:15` (`requires-python = ">=3.11,<3.15"`), `pyproject.toml:40-216` (all core deps `python_version >= '3.14'`), `.nvmrc:1` node `26` vs installed `v24.14.1`; `.venv` Python 3.12.10.
- **Reproduction:** `.venv\Scripts\python.exe --version` → `3.12.10` while `pyproject.toml` declares 3.14 runtime and `CONTRIBUTING.md:120` requires `Python 3.14`.
- **Root cause:** `.venv` rebuilt on old interpreter; `pm`/`uv` `environments = ["python_version >= '3.14'"]` (`pyproject.toml:581`) not honored.
- **Impact:** `import beam_cli.web_server` (`beam_cli/web_server.py:544` doctor probe), `truststore`, `ruamel.yaml 0.18.16`, native wheels may fail on 3.12.
- **Severity:** Medium (startup)
- **Fix:** rebuild via `python -m pm.build_env --source . --out .venv --group dev --group test` on 3.14; pin CI to 3.14.
- **Verification:** NOT VERIFIED at runtime beyond version strings; no install attempted.

### R7 — `setup.py` duplicate Nix guard

- **ID:** R7
- **Location:** `setup.py:34` — `_IN_NIX_BUILD = os.environ.get("BEAM_NIX_BUILD") == "1" or os.environ.get("BEAM_NIX_BUILD") == "1"`
- **Reproduction:** read file.
- **Root cause:** copy-paste; second clause dead.
- **Impact:** none today; maintenance hazard.
- **Severity:** Low
- **Fix:** dedupe to single check; add test `tests/test_packaging_build_guard.py` already present.
- **Verification:** Inspected — verified by read.

### R8 — TTS/STT command idle-timeout resets on any output

- **ID:** R8
- **Location:** `tools/tts_command_provider.py:158-182` (`run_command_provider`, `timeout` is idle timeout; `provider_popen_group_kwargs` at `:139-155`)
- **Reproduction:** configure `tts.providers.<name>.command` that trickles output forever; timeout never fires because “reset whenever the command emits output” (`tts_command_provider.py:161-163`).
- **Root cause:** design choice (slow-but-alive survives) without absolute cap.
- **Impact:** DoS — runaway provider blocks TTS/STT turn indefinitely if it dribbles bytes.
- **Severity:** Medium (long-running sessions)
- **Fix:** add absolute ceiling (e.g., `max(10×idle, 300s)`) alongside idle timeout; kill tree via `terminate_command_process_tree` at `:98-124`.
- **Verification:** Inspected — NOT VERIFIED by execution.

## Further Investigation Candidates (not filed as findings)

- Cron sequential ticker (`cron/AGENTS.md:31-36` — one ticker iterates N profile homes; slow profile delays others).
- Gateway/TUI reconnect replay (`tui_gateway/AGENTS.md:26-32` `open_requests` + `session.events.since`).
- MCP OAuth retries (`pyproject.toml:394-398` mcp 2.0/httpx2/starlette pins).
- `scripts/run_tests.sh` per-file isolation flake retry (`tests/AGENTS.md:31-37`).

## Assessment

Reproducible build breaks are R1 (typecheck) and R2 (pytest). R3–R8 are reliability risks requiring fixes before long-running/multi-task/provider-switching reliability can be claimed. No fixes applied.
