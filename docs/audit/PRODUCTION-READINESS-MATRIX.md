# Beam — Production-Readiness Matrix (PROMPT 12)

> Complements `FINAL-PRODUCTION-READINESS.md` + `MASTER-REMAINING-WORK.md` + `PROMPT-12-ULTIMATE-GAP-ANALYSIS.md`. Status = re-verified 2026-11-08.

| Area | Status | Evidence (current tree) | Remaining / Blocker |
|---|---|---|---|
| Hermes Python runtime | PASS | 0 `hermes_cli` imports; `beam_cli/` canonical | — |
| Hermes Node alias | FAIL | `web/package.json:18-19`, 18 `@hermes/shared` hits in `web/src` (grep) | Migrate A1/A2 (18 files) |
| Nous Portal network | PASS | `beam_billing.py` local stub; defaults `""` (`auth_constants.py:55-56`) | — |
| Nous env vars | PARTIAL | `BEAM_PORTAL_BASE_URL` still read (`auth_beam.py:19`, `oauth.py:440`) | B3 delete or document |
| Billing view models | PARTIAL | `billing_view/usage/subscription_view` fail-open, no network; `NousPortal*` names remain | B4/B5 RPC migration |
| Web typecheck | PASS | `cd web; npx tsc -b . --noEmit` → 0 (re-run) | — |
| Billing tests | PASS | 11 passed (billing + remediation) | — |
| `test_beam_constants.py` | FAIL | 3 failed, 43 passed, 6 skipped (re-run) | R2 test-harness fix (approval) |
| R7/F-R1 fixes | PASS | `tests/test_remediation_batch_9.py` passes; `setup.py:34`, `plugin_catalog.py:84,108` deduped | — |
| Full Python suite | NOT TESTED | `scripts/run_tests.sh` not run | Run full |
| Desktop/Electron | BLOCKED | `tsc -p .` 120s timeout; no e2e | Monolith split + shard |
| Security: query token | FAIL | `web_server.py:475` still frozenset | One-time ticket (S-M1) |
| Security: CORS/Host/Approval | PASS | `web_server.py:818` loopback regex; `approval_floors.py:1-7` | — |
| Security: Electron isolation | PASS | `session-windows.ts:52-55` contextIsolation/sandbox/nodeIntegration | M1 webview scoping pending |
| Security: FS IPC | PARTIAL | `fs-ipc.ts` resolver + 1 MB cap verified | M3 sender-frame checks |
| Dependencies (npm/uv) | FAIL | 28/56 npm, 155 uv (re-run) | D1–D6 patch batches |
| Performance (8 GB) | PARTIAL | Startup 0.002/1.207/2.804s, 19.8 MB peak measured | i5 target, cron slice |
| Windows | PARTIAL | Win32 conditionals present; 3.12 vs 3.14 BLOCKED | Real-machine e2e |
| Marketplace | PARTIAL | Adapters exist (`skills_hub*.py`), NOT live-verified | SHA pin + UI surface (C1) |
| Data integrity | BLOCKED | Atomic writes + lock file path present; crash/disk-full tests NOT TESTED | Failure-injection plan |
| Privacy map | BLOCKED | No central egress table | `data-flow.md` |
| Observability | PARTIAL | Typed errors + health endpoint present; no trace IDs end-to-end | Correlation IDs |
| Docs/Legal | PARTIAL | MIT `LICENSE:3` (Nous 2025, retained per rules); `NOTICE` missing | Add NOTICE |

## Release blockers (P0/P1)

- P0: `_HOME_KEY_CACHE` profile cross-contamination (G-P0-1) — needs TTL + profile-swap tests before beta.
- P0: Privacy data-flow unmapped (G-P0-2) — “local-first” unverified.
- P1: `test_beam_constants.py` 3 failures (R2), token-in-URL (S-M1), `@hermes/shared` alias (A1/A2), provider loop / DoS caps (G-P1-2), cron starvation (G-P1-1).

**Overall: NOT production-ready. Closed beta only after P0/P1 remediation.**
