# Beam — Dependency Security Audit

> PROMPT 8 deliverable #1. Actual scanners run 2026-11-08 on `E:/hermes-agent-main/hermes-agent-main`. No upgrades performed. No packages installed.

## Environment

- `uv 0.12.5`, `npm 11.11.0`, Node `v24.14.1`, Python `.venv` `3.12.10` (project requires 3.14 per `pyproject.toml:40-216`).
- `pip_audit` not installed (`No module named pip_audit`) — not installed per PROMPT 0 rule. Python audit via `uv audit` instead.
- Manifests: `package.json` (2341 B), `package-lock.json` (729,619 B), `uv.lock` (1,201,515 B), `pyproject.toml` (42,334 B, `pyproject.toml:6` `name="beam-agent"`), `web/package.json` (1,679 B), `apps/desktop/package.json` (8,984 B), `apps/shared/package.json` (1,123 B).

## Scanner Results (actual commands)

- `npm audit --omit=dev` → **28 vulnerabilities (9 low, 11 moderate, 5 high, 3 critical)** prod. `npm audit` (all incl. dev) → **56 vulnerabilities (9 low, 27 moderate, 15 high, 5 critical)**. Top hits: `simple-git` `<2.0.1` GHSA-v5rq-49vh-5v5c (`npm audit fix --force` → `simple-git@4.0.2` breaking); `brace-expansion` 4.0.0–5.0.11 3× DoS (GHSA-q2hr-2g5m-vwhr, GHSA-qhr7-859c-m2p7, GHSA-6j4f-fj2g-mc7p); `deepmerge` GHSA-gcqx-w48m-w2h4 via `sanitize-html`; `dompurify ≤3.4.16`; `yaml` → `2.9.1` outside range; `zod <4.6.6` GHSA-mrhx-c7xc-m3w5 (`zod@4.6.7` breaking).
- `uv audit` → **155 known vulnerabilities in 325 packages** (Python 3.14 resolution, `pyproject.toml:581` `environments=["python_version >= '3.14'"]`). Breakdown: `pillow 12.3.0` 59, `pyjwt 2.13.0` 29, `filelock 3.32.4` 12, `httpx2 2.7.0` 10, `aiohttp 3.14.3` 8 (8 GHSA, fixed in `3.14.4`), `oauthlib 3.3.1` 6, `tornado 6.5.8` 6, `urllib3 2.7.0` 6, `mcp 2.0.0` 4, `pyasn1 0.6.4` 4, `brotlicffi 1.2.0.2` 2, `certifi 2026.5.20` 2, `httpcore2 2.7.0` 2, `multidict 6.7.1` 2.

## Findings

| ID | Severity | Location | Evidence | Action (no blind upgrade) |
|---|---|---|---|---|
| D1 | Critical | `package.json:36-54` overrides, `package-lock.json` | `simple-git` GHSA-v5rq-49vh-5v5c; `npm audit` 3 critical prod / 5 critical all | Pin `simple-git>=4.0.2` in own pass with tests; do not `audit fix --force` blindly (breaking `4.x`) |
| D2 | High | `pyproject.toml:110` `cryptography==50.0.1`, `pyproject.toml:98` `urllib3>=2.7.0,<3` | `pyjwt` 29 + `pillow` 59 + `filelock` 12 = majority of 155 | Prioritize `cryptography`/`urllib3`/`pyjwt` floors first (direct network/auth surface); `pillow` 59 are image-decode DoS — review codec usage |
| D3 | Medium | `aiohttp==3.14.3` at `pyproject.toml:265,272,285,402,405` (5× pinned) | 8 GHSA, fixed in `3.14.4` | Bump floor to `3.14.4` (patch, same minor) after `pm lock` per `pm/AGENTS.md:11-12` |
| D4 | Low | `fastapi>=0.104.0,<1` at `pyproject.toml:137`, `uvicorn>=0.31.0,<1` at `:143`, `python-multipart>=0.0.9,<1` at `:150`, `uvicorn==0.41.0` at `:489` | Ranges, not exact pins; policy says exact pins ( `pyproject.toml:20-32` comment) | Tighten to exact or documented ranges; `fastapi==0.133.1` at `:488` already exact in `web` extra |
| D5 | Low | Duplicate HTTP stack: `httpx[socks]==0.28.1` (`:51`) + `httpx2==2.7.0` (`:396,411`) + `requests==2.33.0` (`:57`) + `urllib3>=2.7.0,<3` (`:98`) | `mcp 2.0` moved to `httpx2` (`:387-393` comment) | Keep both only while `mcp==2.0.0` present; audit removal after MCP upgrade; consolidating saves ~MBs on 8 GB box |
| D6 | Info | `pyproject.toml:56` `ruamel.yaml==0.18.16` (0.18.17 breaks Win ARM64), `pyproject.toml:126` psutil git SHA for Android, `pyproject.toml:216` `nemo-relay>=0.10,<0.11` 5-platform matrix | Git URL pinned to SHA (policy-compliant per `pm/AGENTS.md:9-10`) | No action; monitor psutil upstream #2891 |

## Licensing / Scripts

- Licenses: `package.json:24` `MIT`, `pyproject.toml:17` `MIT`. `allowScripts` at `package.json:59-69` explicitly disables `unicode-animations`, allows `esbuild@0.28.1`, `node-pty@1.1.0`, `electron@40.10.2`, `fsevents`, `get-windows`, `lefthook` — necessary postinstall surface, no malicious script flagged by audit.
- `overrides` at `package.json:36-54` (`lodash 4.18.1`, `yauzl ^3.3.1`, `protobufjs ^8.7.1`, etc.) — version pins to dodge known advisories; keep in sync with `npm audit`.

## Recommended Batches

1. Patch-only floors: `aiohttp 3.14.4`, `urllib3` patch, `certifi` refresh → `pm lock`, rerun `uv audit`.
2. `simple-git` major (4.x) with desktop update repro (`apps/desktop/electron/app-updater.ts`) + tests.
3. `pillow`/`pyjwt` triage (decode vs. auth surface) before bump.
4. Consolidate `httpx` vs `httpx2` after `mcp` range review.
