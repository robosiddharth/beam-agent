# Beam — Final Production-Readiness and Zero-Legacy Verification (PROMPT 10)

> Independent re-audit 2026-11-08. Earlier reports treated as claims, re-verified against current tree. **Beam is NOT production-ready** — substantial remediation remains (see Release Blockers).

## Executive Summary

- **Zero-legacy:** Python `hermes_cli` runtime is gone (PASS). Node `@hermes/shared` alias and `BEAM_PORTAL_BASE_URL` env reads remain (PARTIAL). Portal network code in `beam_cli/beam_billing.py` removed (PASS). `portal.beam.ai` hardcoded defaults removed in edited paths; residual env-var reads + `NousPortal*` type names remain.
- **Application:** targeted Python tests PASS (11/11), web typecheck PASS, ruff PASS (targeted). Full Python suite, Electron suite, desktop typecheck NOT TESTED/BLOCKED (timeout).
- **Security:** token-in-URL Medium still present (FAIL). Approval/FS IPC/CORS/Host guards intact (PASS). TLS off only when operator opts in (PASS).
- **Reliability:** 3 pre-existing `test_beam_constants.py` failures persist (FAIL, test-harness bug documented in `remediation-tracker.md`).

## A. Zero-Nous and Zero-Hermes Verification

| Check | Status | Evidence |
|---|---|---|
| `hermes_cli` Python runtime imports | **PASS** | `grep from hermes_cli\|import hermes_cli --include="*.py"` in repo → 0 hits. No `hermes_cli/` dir (`Test-Path` False). `beam_cli/` canonical. |
| `portal.beam.ai` hardcoded URLs | **PARTIAL** | `grep portal.beam` in `beam_cli/beam_billing.py`, `agent/billing_links.py`, `beam_cli/auth_beam.py` (defaults), `beam_cli/beam_account.py` → 0 hits. Remaining: `beam_cli/auth_beam.py:19` + `beam_cli/web_routers/oauth.py:440` read `BEAM_PORTAL_BASE_URL` env var (no default host); `agent/subscription_view.py:175` `_DEV_FIXTURE_PORTAL="https://portal.beam.ai/billing"`; `agent/account_usage.py:147` / `agent/billing_usage.py:5,122` docstrings mention `NousPortalAccountInfo`. |
| Nous billing/subscription/portal systems | **PARTIAL** | `beam_cli/beam_billing.py` network removed (Batch 1, local stub). View models remain: `agent/billing_view.py`, `agent/billing_usage.py`, `agent/subscription_view.py` (fail-open, no network in inspected ranges). `NousPortalAccountInfo` dataclass names in `beam_cli/beam_account.py:38` remain (naming only). |
| Node `@hermes/shared` | **FAIL** | `web/package.json:18-19` dual `@beam/shared`+`@hermes/shared` → same `apps/shared` (`apps/shared/package.json:2` name `@beam/shared`). `web/tsconfig.app.json:22-27` maps both. 18 remaining `from "@hermes/shared"` in `web/src/**` (e.g., `web/src/themes/presets.ts:1`, `web/src/lib/eventsFeedClient.ts:13`). One file migrated (`gatewayClient.ts` in PROMPT 6). Migration of remaining 18 required before zero. |
| Legal attribution | **PASS** | `LICENSE`, `SECURITY.md`, `contributors/` emails retained verbatim (not counted as product identity). |

## B. Full Application Verification

| Check | Status | Command / Evidence |
|---|---|---|
| Targeted Python (billing + remediation) | **PASS** | `pytest -q tests/beam_cli/test_beam_billing_request.py tests/beam_cli/test_billing_portal_url.py tests/agent/test_billing_links.py tests/test_remediation_batch_9.py` → `11 passed in 8.21s` |
| Full Python suite | **NOT TESTED** | `scripts/run_tests.sh` full run not executed (would rebuild PM env; multi-hour). |
| Web TypeScript | **PASS** | `cd web; npx tsc -b . --noEmit` → exit 0 |
| Desktop TS/Electron | **BLOCKED** | `npx tsc -p . --noEmit` 120s timeout (PROMPT 0); `npm run test:desktop` not run. |
| Linting (targeted) | **PASS** | `ruff check setup.py beam_cli/plugin_catalog.py beam_cli/beam_billing.py agent/billing_links.py tests/test_remediation_batch_9.py` → All checks passed |
| Startup / imports | **PASS** | `import beam_cli, beam_cli.main` → `startup OK` |

## C. Security Verification

| Finding | Status | Evidence |
|---|---|---|
| Query token `/api/files/download?token=` (`beam_cli/web_server.py:475`) | **FAIL** | Still `frozenset({"/api/files/download"})`; token in URL logs/history. Medium, `REQUIRES APPROVAL` for ticket redesign. |
| TLS off (`ss1_verify:false`) | **PASS** | `agent/ssl_verify.py:151-158` opt-in only with warning; defaults via `truststore`. `auth_beam` defaults now `""` (Batch 2). |
| `shell=True` in TTS | **PASS** (by design) | `tools/tts_command_provider.py:180`, placeholders quoted at `:54-60`, env scrubbed at `:168`. `command` is operator config. |
| CORS / Host rebinding | **PASS** | `web_server.py:818` loopback-only regex; `host_header_middleware` at `:636-653`. |
| Approval floors | **PASS** | `tools/approval_floors.py:1-7` runs before yolo/mode=off. |
| `shell=True` grep | — | 4 hits total; 3 are comments/docs (`plugin_guard_context.py:620`, `tts_command_provider.py:142,176`), 1 real (`:180` above). |

## D. Windows Compatibility

- **PARTIAL:** PowerShell shell, `%LOCALAPPDATA%` beam home, `win32` conditional deps (`tzdata`, `pywinpty`, `concurrent-log-handler` at `pyproject.toml:116-201` verified). `.venv` `3.12.10` vs project `3.14` markers → **BLOCKED** for authoritative Windows e2e; `windows-venv-e2e.yml` live lane not executed here.

## E. Final Report Summary

**Executive summary:** Core agent/CLI/tools architecture is Beam-owned and runs locally. GatewayClient migration, billing network removal, and billing-link neutrality are verified. However, Node legacy namespace (`@hermes/shared`), portal env-var reads, `NousPortal*` naming, one Medium token-in-URL issue, 3 persistent test failures, and 155 Python + 28–56 npm dependency vulnerabilities prevent a production-ready claim.

**Release blockers (must fix before ship):**
1. `tests/test_beam_constants.py` 3 failures (test-harness ` _set_home` deleting `BEAM_HOME` — fix test or prove harness).
2. `@hermes/shared` → `@beam/shared` migration for remaining 18 `web/src` imports + `web/package.json:19` / `tsconfig.app.json:25-27` alias removal.
3. `BEAM_PORTAL_BASE_URL` env-var reads (`auth_beam.py:19`, `oauth.py:440`) — delete or document as required for self-hosted.
4. `agent/subscription_view.py:175` dev-fixture portal URL + `NousPortal*` names in view models (rename behind RPC migration).
5. High-severity npm (`simple-git`, `brace-expansion`, `zod`) + critical Python (`pillow 59`, `pyjwt 29`) — patch batches with `pm lock`.

**Known limitations:** Full test suite, Electron e2e, Docker/Nix build, and real-hardware i5 timing NOT TESTED. Performance baseline measured on 7.7 GB host (`TotalVisibleMemorySize 8069736 KB`), not the i5-1035G1 target.

**Overall status: PARTIAL — some requirements verified, not production-ready.**
