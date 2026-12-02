# URL Inventory

- **Audit Run ID:** `2026-11-30T1316Z_9cffe64`
- **Scope:** Full repository scan across `.py`, `.ts`, `.tsx`, `.js`, `.mjs`, `.cjs`, `.json`, `.yml`, `.yaml`, `.toml`, `.sh`, `.ps1`, `.bat`, `.html`, `.md` (excluding `.git`, `.venv`, `node_modules`, `audit-results`, `dist*`).
- **Totals:** `2,188` unique external hosts discovered; `132` raw Nous/Hermes hits (majority in `plugin-catalog/` third-party plugin repo metadata and `docs/`); `243` non-test `example.com`/`placeholder` hits (all in UI `placeholder="..."` attributes, docstrings, or skill docs).

| URL / Host | Location | Purpose | Classification | Action & Verification |
| --- | --- | --- | --- | --- |
| `https://hermes-agent.nousresearch.com` | `apps/desktop/src/lib/plugin-catalog.ts:26`, `embedded-hub-picker.tsx:21`, `hub-iframe-policy.ts:8`, `main.ts:7324` | Skills Hub & Plugins Marketplace catalogue | **RESTRICTED MARKETPLACE URL** | Preserved & isolated; `HUB_PICKER_URL` updated to `/marketplace?kind=skills&embed=picker` (`200 OK`); `/docs/plugins` -> `200` (redirects to `/marketplace?kind=plugins`); `/docs/api/plugins.json` -> `200` (redirects to `nousresearch.github.io/hermes-agent/docs/api/plugins.json`) |
| `https://nousresearch.github.io` | Previously `apps/desktop/electron/hub-iframe-policy.ts:10`, `main.ts:7324` | Unapproved marketplace fallback origin | **PROHIBITED / REMOVED** | Removed `BEAM_HUB_FALLBACK_ORIGIN` from `hub-iframe-policy.ts`, `main.ts`, `window-open-policy.test.ts`, and `test_marketplace_url_policy.py` |
| `https://beam-assets.nousresearch.com/` | `.github/workflows/desktop-bundle-smoke.yml:8` (comment) | Example `public-base` CLI flag in comment | **INVALID / OBSOLETE** | Replaced with `<r2-public-base-url>` placeholder |
| `https://beam-assets.nousresearch.com/Beam-Setup.dmg` | `.github/workflows/install-e2e-macos-run.yml:54` | Default `dmg-url` input | **INVALID / OBSOLETE** | Removed default (`default: ''`); caller/CI stages artifact |
| `https://beam-assets.nousresearch.com/Beam-Setup.exe` | `.github/workflows/install-e2e-windows-run.yml:79` | Default `setup-exe-url` input | **INVALID / OBSOLETE** | Removed default (`default: ''`); caller/CI stages artifact |
| `https://hermes-assets.nousresearch.com/Hermes-Setup.dmg` | `tests/install/macos-desktop-e2e.sh:52` | Default `DMG_URL` fallback | **INVALID / OBSOLETE** | Removed default (`DMG_URL=""`); fails clearly if unstaged |
| `https://hermes-assets.nousresearch.com/Hermes-Setup.exe` | `tests/install/windows-e2e.ps1:112` | Default `SetupExeUrl` fallback | **INVALID / OBSOLETE** | Removed default (`$SetupExeUrl = ""`); fails clearly if unstaged |
| `https://inference-api.nousresearch.com/v1` | `tests/fixtures/provider_wire_snapshot.json:3196,8221` | Historical wire-format test fixture | **TEST-ONLY** | Retained inside `tests/fixtures/` only |
| `https://beam-agent.nousresearch.com.evil.example` | `apps/desktop/electron/window-open-policy.test.ts:24,106` | Negative origin-spoofing security test | **TEST-ONLY** | Retained |
| `https://github.com/NousResearch/beam-agent.git` | `scripts/install.{ps1,sh}`, `scripts/update-test/`, `tests/install/` | Upstream git clone / updater source | **VALID AND REQUIRED** (or upstream repo ref) | Left intact; outside runtime Nous services |
| `https://example.com` / `https://api.example.com/v1` | `web/src/pages/*.tsx`, `tools/*.py`, `skills/**/*.md` | Form `placeholder="..."`, docstrings, skill examples | **PLACEHOLDER (UI/DOC)** | Verified 0 hardcoded `example.com` production API calls |
