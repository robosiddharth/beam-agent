# Beam — Master Remaining-Work Register (Mission 11 Reconciliation)

> Reconciliation-only 2026-11-08. No application source modified. All statuses re-verified against current tree (`main` @ `435d268a`, 6327 files changed vs HEAD, 53730+/124282-). Reports read: `FINAL-PRODUCTION-READINESS.md`, `nous-removal-results.md`, `remediation-tracker.md`, `architecture-inventory.md`, `security-backend.md`, `security-agent-desktop.md`, `reliability-bugs.md`, `dependencies.md`, `performance.md`, `marketplace-preservation.md`. Historical counts re-checked: `npm audit --omit=dev` → **28 vulns (9 low, 11 moderate, 5 high, 3 critical)** (unchanged); `uv audit` → **155 known vulns / 325 packages** (unchanged); targeted pytest → **11 passed**; `test_beam_constants.py` → **3 failed, 43 passed, 6 skipped** (unchanged); `web tsc` → exit 0. Earlier reports were accurate on these points; no material inaccuracy found except note in §8.

## Categories

### A. Hermes Architecture Decoupling

- **A1** — 18 `@hermes/shared` imports in `web/src/**` (grep: 18 matches incl. comments; e.g., `web/src/themes/presets.ts:1`, `web/src/lib/eventsFeedClient.ts:13`, `web/src/i18n/context.tsx:1`). Only `gatewayClient.ts:22` migrated to `@beam/shared` (`gatewayClient.ts:17-22` `buildBeamWebSocketUrl`). *Status:* **INCOMPLETE**, High, Depends: `apps/shared/package.json:2` `@beam/shared` already canonical. Approval: No (routine import rename, but 18 files — batch with tests). Verify: `grep -rn "@hermes/shared" web/src` → 0; `cd web; npx tsc -b . --noEmit` → 0. Done: alias removed + tsc green.
- **A2** — Dual package alias `web/package.json:18-19` + `web/tsconfig.app.json:22-27` (`@beam/shared` and `@hermes/shared` → same dir). *Status:* **INCOMPLETE**, Medium, Depends: A1. Verify: `web/package.json` single `@beam/shared`; tsc green. Done: alias deleted.
- **A3** — `hermes_cli` compat contract. `tests/compat/old_updater_surface.json:40+` lists `hermes_cli/*` paths. Code now `beam_cli/` only; 0 runtime `from hermes_cli` (grep 0). *Status:* **COMPLETED AND VERIFIED** (runtime), compat JSON retained **LEGALLY REQUIRED** (old-updater shim). Do not delete mirror until frozen surface retired.
- **A4** — Catalog/script branding (`plugin-catalog/hermes-*.yaml` ~100 files incl. `hermes-nous-prices.yaml`, `scripts/update-test/hermes-*.sh/.ps1`, `website/static/img/nous-logo*.png`). *Status:* **NOT STARTED**, Low, Marketplace §5 protection: rename needs `removed.yaml` entries + SHA re-review. Verify: `glob plugin-catalog/hermes-*.yaml` → 0. Approval: Yes (marketplace catalog change).

### B. Nous Infrastructure Elimination

- **B1** — `portal.beam.ai` defaults. Deleted in `beam_cli/beam_billing.py` (Batch 1), `agent/billing_links.py:30` (Batch 2), `beam_cli/auth_beam.py:5-6` (Batch 2 → `""`), `beam_cli/beam_account.py:163` topup base → `""`. Verified `grep portal.beam` in 4 files → 0. *Status:* **COMPLETED AND VERIFIED**.
- **B2** — `is_beam_inference_route` + Beam-hosted routing. `agent/billing_links.py:32-35` now `return False`; `build_billing_block:37-46` Beam branch deleted. Independent links verified (`OpenAI …`). *Status:* **COMPLETED AND VERIFIED** (`tests/agent/test_billing_links.py` 2/2, now False).
- **B3** — `BEAM_PORTAL_BASE_URL` reads remain: `beam_cli/auth_beam.py:19`, `beam_cli/web_routers/oauth.py:440`. Defaults already `""` (`auth_constants.py:55-56`, `auth_beam.py:5-6`). *Status:* **INCOMPLETE**, Medium, Requires env-var deletion approval (self-hosted override). Verify: `Select-String BEAM_PORTAL_BASE_URL beam_cli` → 0.
- **B4** — `agent/billing_view.py`, `agent/billing_usage.py`, `agent/subscription_view.py` view models (fail-open, no network in inspected ranges). Still parse `NousPortalAccountInfo` (`billing_usage.py:5,122`, `account_usage.py:147`). Production importers: none found (tests only) — `grep` shows callers are `tests/tui_gateway/test_billing_rpc.py`, `test_subscription_cli.py`. *Status:* **INCOMPLETE**, High (touches `tui_gateway` billing RPC contracts). Requires `tui_gateway` contract migration approval.
- **B5** — `NousPortalAccountInfo` / `NousPaidServiceAccessInfo` type names (`beam_cli/beam_account.py:38`, `agent/billing_usage.py:122`). Local JWT parsing only, no network. *Status:* **INCOMPLETE**, Low, Breaking import rename — approval required.
- **B6** — `agent/subscription_view.py:175` `_DEV_FIXTURE_PORTAL = "https://portal.beam.ai/billing"`. *Status:* **INCOMPLETE**, Low, Requires fixture-policy approval. Verify: `grep portal.beam agent/subscription_view.py` → 0.

Status labels for §4: B1/B2 **COMPLETED AND VERIFIED**; B3–B6 **INCOMPLETE**; note legal/test fixtures **LEGALLY REQUIRED** only for `LICENSE`/`CONTRIBUTORS` (retained).

### C. Marketplace Preservation and Remediation

Preserved intact (verified present): `tools/skills_hub*.py`, `tools/skills_guard.py`, `beam_cli/skills_hub.py`, `beam_cli/plugin_catalog.py`, `beam_capabilities/marketplace.py`, `optional-skills/`, `plugin-catalog/`, `optional-mcps/`, Desktop `/api/skills/hub/*` (`apps/desktop/src/api/skills.ts:105-169`). Registry integrations exist but **IMPLEMENTED BUT NOT VERIFIED** live: ClawHub (`tools/skills_hub_clawhub.py:66`), skills.sh (`skills_hub_skillssh.py:24-29`), LobeHub (`skills_hub_sources.py:276`), GitHub (`skills_hub_github.py:28-32,73-75`), well-known (`:21`). No live calls in audits.

- **C1 (F-M1)** — No SHA pin for ClawHub/LobeHub ZIP fetches (`skills_hub_clawhub.py:67-71`). *INCOMPLETE*, Low, Depends: `HubLockFile` contract.
- **C2 (F-R1)** — `beam_cli/plugin_catalog.py:108` duplicate `requires_beam` — **COMPLETED AND VERIFIED** (PROMPT 9 fix, `test_plugin_catalog_requires_beam_single_key` passes).
- **C3 (F-M2/F-R2/F-R3)** — Cache fallback silent-entry + concurrent-install UX not live-verified. *INCOMPLETE*, Low.

### D. Security Vulnerability Remediation

- **S-M1** — Query token `beam_cli/web_server.py:475` `/api/files/download?token=` (logs/history leak). *INCOMPLETE*, Medium, Requires ticket redesign approval. Verify when fixed: no `?token=` path + one-time ticket test.
- **S-L1** — TLS off opt-in (`agent/ssl_verify.py:151-158`) — **FALSE POSITIVE** (explicit per-provider `ssl_verify:false` with warning; defaults via `truststore` verified).
- **S-L2** — `shell=True` TTS (`tools/tts_command_provider.py:180`) — **FALSE POSITIVE** (operator config + quoted placeholders `:54-60`).
- **S-L3** — YAML `beam_yaml.py:23-25` ruamel `typ="safe"` — **FALSE POSITIVE**.

### E. Runtime Bugs and Reliability

- **R1** `gatewayClient.ts` TS2724 — **COMPLETED AND VERIFIED** (PROMPT 6, re-verified tsc 0).
- **R2** `test_beam_constants.py` 3 failures — **INCOMPLETE**, Medium, Requires approval (test harness `_set_home` `delenv` at `tests/test_beam_constants.py:531-533`; product `get_beam_dir` correct). Verified still failing: `3 failed, 43 passed, 6 skipped`.
- **R3** `beam_constants.py` 26× self-assign PLW0127 — **INCOMPLETE**, Low, Requires seam-removal approval.
- **R4** Desktop monolith timeout 120s — **INCOMPLETE**, Medium, Architectural.
- **R5** Vitest 60s timeout — **INCOMPLETE**, Low.
- **R6** venv `3.12.10` vs `pyproject.toml` 3.14 — **REQUIRES APPROVAL**, Medium (env rebuild).
- **R7** `setup.py:34` duplicate — **COMPLETED AND VERIFIED** (PROMPT 9).
- **R8** TTS idle-timeout reset (`tools/tts_command_provider.py:161-163`) — **INCOMPLETE**, Medium, Needs absolute-ceiling design.

### F. Dependency Vulnerabilities and Upgrades

`npm audit --omit=dev` 28 (9/11/5/3), all 56 (9/27/15/5); `uv audit` 155 (pillow 59, pyjwt 29, filelock 12, httpx2 10, aiohttp 8). Counts match `dependencies.md` — historical numbers **still current**. **Status: NOT STARTED**, Critical→Low. All upgrades require `pm lock` approval and targeted tests. Do not bulk `npm audit fix --force` / `uv sync --upgrade`.

### G. Performance Optimization

Measured: `beam_cli` 0.002s, `beam_cli.main` 1.207s, `web_server` 2.804s, peak 19.8 MB (`performance.md`). Bounded caches, sequential cron ticker, FastAPI import cost documented. **Status: NOT STARTED**, Low. Next: lazy-router split + cron slice with benchmarks on i5 target.

### H. Desktop and Frontend Verification

- Web tsc **COMPLETED AND VERIFIED** (0).
- Desktop `tsc` + Vitest — **NOT TESTED / BLOCKED** (timeouts §3).
- `webviewTag:true` (`session-windows.ts:53`) + `devTools:true` + `autoplayPolicy` (`:56-58`) + `will-attach-webview` (`main.ts:13697`) — **INCOMPLETE**, Medium, Requires scoping approval (M1).

### I. Windows Compatibility and Packaging

- Win32 conditionals (`tzdata`, `pywinpty`, `concurrent-log-handler` `pyproject.toml:116-201`), `%LOCALAPPDATA%` home, drive paths: code present, not e2e-tested. `.venv` 3.12 vs 3.14 blocks authoritative Windows run. `windows-venv-e2e.yml` NOT TESTED. `setup.py` Nix guard verified (`test_setup_nix_build_flag_is_bool` passes). Docker/Nix builds NOT TESTED. *Status:* **PARTIAL**.

### J. Approval-Required Architectural Changes

R2 test fix; S-M1 ticket; M1 webview scoping; M2 auto-approve allowlist (`delegate_tool_child_run.py:833`); R4 monolith split; R6 env rebuild; R3 seam removal; R8 timeout ceiling; M3 IPC sender-frame checks (`fs-ipc.ts:39-246`); D1–D6 bumps; `NousPortal` rename; `tui_gateway` billing RPC migration; catalog branding rename. **None approved yet** — see Approval Register §7 of Mission 11.

### K. Final Production Verification

Full suite, Electron e2e, Docker, Nix, live registry, real-machine i5 timing: **NOT TESTED / BLOCKED**. When done: `scripts/run_tests.sh`, desktop `test:desktop`, `uv.lock` + packaged-app smoke.

## Duplicates and Conflicts (§8)

- R1 appeared in `reliability-bugs.md`, `remediation-tracker.md`, `FINAL-PRODUCTION-READINESS.md` — single item, now **fixed**; pending lists in older reports stale for R1/R7/F-R1.
- `is_beam_inference_route` True→False change (Batch 2) contradicts `nous-removal-results.md` Remaining Scope note; test updated to False — consolidated as B2 fixed.
- `NousPortalAccountInfo` appears in `nous-removal-results.md`, `FINAL-PRODUCTION-READINESS.md`, and `remediation-tracker.md` — same item B5, kept once.
- `pillow/pyjwt` counts repeated in `dependencies.md` and `FINAL-PRODUCTION-READINESS.md` — same D-item, historical counts verified current.
- Conflict: “`BEAM_PORTAL_BASE_URL` removed” (Batch 1 note) vs current `auth_beam.py:19` + `oauth.py:440` reads — Batch 1 removed it from `beam_billing.py` only; env reads elsewhere persist (B3).

## Recommended Next Execution Batch

**A1+A2 (@hermes/shared migration)** — Why next: highest risk reduction per cost; it is the only remaining **runtime-required** Hermes dependency (Node) and blocks zero-Hermes claim, while Python is already clean. Affects: `web/src/**` (18 matches), `web/package.json`, `web/tsconfig.app.json`. Must remain untouched: marketplace modules, `agent/billing_*`, `beam_cli/beam_billing.py` contract, `tests/test_beam_constants.py`. Risks: 18-file churn; `web/tsconfig` alias removal may break Vitest if aliases missed. Tests: `cd web; npx tsc -b . --noEmit` (must stay 0), `grep -rn "@hermes/shared" web/src` → 0, `pytest -q tests/beam_cli/test_beam_billing_request.py tests/agent/test_billing_links.py tests/test_remediation_batch_9.py` (11 passed baseline). Done: 0 `@hermes/shared` hits + tsc green + billing tests green.
