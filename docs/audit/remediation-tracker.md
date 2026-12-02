# Beam — Remediation Tracker (PROMPT 9)

> Controlled remediation pass, 2026-11-08. Each finding verified against current code before acting. No unrelated rewrites. No tests weakened. `tests/test_beam_constants.py` left at baseline (not modified).

## Prioritized Findings

Priorities: Critical → High → Data-loss/priv-esc → Crashes → Broken migrations → Medium → Low.

| ID | Severity | Location | Status | Notes |
|---|---|---|---|---|
| R1 | High (build break) | `web/src/lib/gatewayClient.ts:18` Hermes import | **FIXED AND VERIFIED** | Fixed in PROMPT 6 Batch 1 (`@hermes/shared`→`@beam/shared`, `buildHermesWebSocketUrl`→`buildBeamWebSocketUrl`). Re-verified this pass: `cd web; npx tsc -b . --noEmit` → exit 0. |
| R7 | Medium (maintenance) | `setup.py:34` duplicate `BEAM_NIX_BUILD` check | **FIXED AND VERIFIED** | Deduped `or` clause. New `tests/test_remediation_batch_9.py::test_setup_nix_build_flag_is_bool` passes (1/0 → True/False). |
| F-R1 | Low (data) | `beam_cli/plugin_catalog.py:84-85,108` duplicate `requires_beam` | **FIXED AND VERIFIED** | One dataclass field + one dict key kept. New `test_plugin_catalog_requires_beam_single_key` passes. |
| R2 | Medium | `tests/test_beam_constants.py:531-554` (3 failures) | **NOT FIXED** (documented) | Root cause: `_set_home` does `monkeypatch.setenv("BEAM_HOME",...)` then immediately `delenv` (lines 531-533), so `get_beam_home()` falls back to sandbox home while fixture creates `legacy` file in `tmp_path`. Product code `get_beam_dir` (`beam_constants.py:466-478`) and `_legacy_path_has_content` (`:619-641`) are correct (file → occupied → legacy path). Test-helper bug, not product bug. Fix requires changing test harness — **REQUIRES APPROVAL** per PROMPT 9 scope guard. Baseline preserved: re-ran `pytest -q tests/test_beam_constants.py` → still `3 failed, 43 passed, 6 skipped`. |
| S-M1 | Medium | `beam_cli/web_server.py:473-482` query `?token=` for `/api/files/download` | **REQUIRES APPROVAL** | Token in URL leaks via logs/history. Fix = short-lived one-time ticket (architectural, touches `dashboard_auth` + Desktop). Not patched in this batch. |
| M1 | Medium | `apps/desktop/electron/session-windows.ts:53` `webviewTag:true` | **REQUIRES APPROVAL** | Global opt-in for chat windows; `will-attach-webview` (`main.ts:13697-13698`) mitigates but requires boundary audit. |
| M2 | Medium | `tools/delegate_tool_child_run.py:833` auto-approve | **REQUIRES APPROVAL** | Single boolean covering all child tools; needs per-tool allowlist design. |
| M3 | Low | `apps/desktop/electron/fs-ipc.ts:39-246` FS IPC | **NOT FIXED** (hardened, documented) | `writeText`/`rename`/`trash` via `resolveRequestedPathForIpc`, 1 MB cap, recoverable trash. No bypass demonstrated. |
| R3 | Low | `beam_constants.py:19,46-48,56,82,145,187-188,203,228,241-243,275,279,286,311,438,481,490,549,600,658,913,932` PLW0127 | **NOT FIXED** | 26× `x = x` seams. Deleting all is higher-risk than lint value; per `tools/AGENTS.md` patch seams are load-bearing. Needs design approval to remove vs. noqa. |
| R4 | Medium | `apps/desktop/electron/main.ts` 18k-line monolith, `apps/desktop/package.json:56` 4-project tsc | **NOT FIXED** | Timeout 120s reproduced in PROMPT 0. Requires facade split — architectural. |
| R5 | Low | `web/package.json:14` vitest cold start | **NOT FIXED** | 60s timeout on single file. Build-time only. |
| R6 | Medium | `.venv` 3.12.10 vs `pyproject.toml:40-216` 3.14 markers | **REQUIRES APPROVAL** | Rebuild via `pm.build_env` on 3.14 — environment change, not code patch. Documented in PROMPT 0. |
| R8 | Medium | `tools/tts_command_provider.py:161-163` idle timeout resets on output | **NOT FIXED** | Needs absolute-ceiling design + idle-timeout tests. Left documented. |
| D1-D6 | High→Low | `package-lock.json`/`uv.lock`, `pyproject.toml:137` ranges, `httpx/httpx2` dup | **REQUIRES APPROVAL** | `npm audit` 28/56 vulns, `uv audit` 155 vulns. Upgrades require `pm lock` + targeted tests (Batch plan in `docs/audit/dependencies.md`). Not bulk-upgraded. |
| F-M1-M3 | Low | Marketplace trust / catalog fallback | **NOT FIXED** | SHA-pinning for ClawHub/LobeHub needs `HubLockFile` contract change — architectural (see `marketplace-preservation.md` J Batch 3). |
| P1-P5 | Low | Performance (startup 2.8s `web_server`, cron sequential ticker, httpx dup) | **NOT FIXED** | Baseline measured (`performance.md`). Lazy-load routers + ticker slice need benchmarks — separate batch. |

## Actions This Pass (minimal, reversible)

- `setup.py:34`: `os.environ.get("BEAM_NIX_BUILD") == "1" or os.environ.get(...) == "1"` → `os.environ.get("BEAM_NIX_BUILD") == "1"`.
- `beam_cli/plugin_catalog.py:84-85`: removed second `requires_beam: str = ""`.
- `beam_cli/plugin_catalog.py:108`: `"requires_beam": self.requires_beam or self.requires_beam, "requires_beam": self.requires_beam or self.requires_beam` → `"requires_beam": self.requires_beam`.
- New `tests/test_remediation_batch_9.py` (2 tests, behavior-only; no source-reading).

## Verification (executed)

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_remediation_batch_9.py tests/test_packaging_build_guard.py tests/agent/test_billing_links.py
# 6 passed in 8.45s

cd web; npx tsc -b . --noEmit
# exit 0

& ".\.venv\Scripts\python.exe" -m ruff check setup.py beam_cli/plugin_catalog.py tests/test_remediation_batch_9.py
# All checks passed!
```

`tests/test_beam_constants.py` baseline unchanged (3 failures above). No other tests deleted or weakened.

## Remaining for Next Batch

Architecture-level items (S-M1 ticket flow, M1 webview scoping, M2 auto-approve allowlist, R4 monolith split, R6 env rebuild, D1-D6 dependency bumps) each require a design plan and approval before code changes. No further code modified in this pass.
