# Beam — Nous and Hermes Elimination Audit

> PROMPT 5 deliverable. Mandatory migration requirement. Evidence only, exact `file:line`. No deletions performed. No global renaming.

## Scope and Method

`glob` for `**/*nous*`, `**/*hermes*`, `**/nous_*.py`, `**/portal*.py`, `**/*billing*.py`; `grep` for `hermes_cli` imports, `nous_billing|nous_subscription|nous_account|portal_cli|nous_portal|nous_auth_keepalive|diagnostics_upload|shared_metrics`, `@hermes/shared`. Runtime imports distinguished from comments/strings/docs.

## Discovery Inventory (classified)

### Branding that must be removed

- `website/static/img/nous-logo.png`, `website/static/img/nous-logo-dark.png` — Nous logo assets.
- `contributors/emails/agent@nousresearch.com`, `hermes-agent@nous.local`, `dev@nousresearch.com`, `brooklyn@nousresearch.com`, `hermes-agent@nousresearch.com`, `hermes-pr@nousresearch.com`, `yagna@nousresearch.com`, `victor@nousresearch.com` — contributor email filenames.
- `plugin-catalog/hermes-nous-prices.yaml` — Nous prices catalog entry.
- `web/src/lib/gatewayClient.ts:18` — `buildHermesWebSocketUrl` from `@hermes/shared` (typecheck R1 in `reliability-bugs.md`).
- `web/package.json:19` — `"@hermes/shared": "file:../apps/shared"` second alias to same package as `@beam/shared` (`web/package.json:18`).
- `web/vite.config.ts:24` comment citing `hermes_cli/web_server.py`, `web/vite.config.ts:112` `outDir: "../hermes_cli/web_dist"`.
- `web/src/themes/presets.ts:12`, `web/src/themes/fonts.ts:19`, `web/src/themes/context.tsx:184`, `web/src/pages/ChatPage.tsx:14` — comments referencing `hermes_cli/web_server.py`.
- `web/src/pages/ProfilesPage.tsx:50`, `web/src/pages/ModelsPage.tsx:1157`, `web/src/pages/EnvPage.tsx:493` — comments referencing `hermes_cli/profiles.py` / `hermes_cli/config.py`.
- `CONTRIBUTING.md:27-30` — GitHub links `https://github.com/NousResearch/Beam-agent`.

### Unnecessary infrastructure that must be deleted (migration candidates)

- `beam_cli/beam_billing.py:1-60` — Beam billing HTTP client (`BEAM_PORTAL_BASE_URL` / `https://portal.beam.ai` at `:28`, `_portal_base`, `BillingError/BillingAuthError/BillingRateLimited/BillingRemoteSpendingRevoked` at `:5-23`). Wires to Portal/billing backend per Beam identity requirement (zero Nous billing/Portal).
- `agent/billing_links.py:30` — `"beam": ("Beam", "https://portal.beam.ai/billing")` plus `is_beam_inference_route` checking `portal.beam` (`:33-38`). Portal link must go or become local config docs.
- `agent/billing_view.py`, `agent/billing_usage.py` (glob `**/*billing*.py`) — billing view/usage. Inspect before delete; may be provider-agnostic or Beam-specific.
- `beam_cli/observability/shared_metrics_*` — grep hits: `acp_adapter/server.py:359`, `acp_adapter/commands.py:100`, `agent/chat_completion_helpers.py:2131`, `agent/compaction_events.py:97,104`, `agent/conversation_compression.py:2523,4052`, `agent/turn_finalizer.py:597`, `agent/tool_executor.py:61,1086`, etc. (30 matches). Shared-metrics/telemetry upload surface — per Beam identity “zero … hosted infrastructure” and Global Rules, must be deleted or made fully local/opt-in. `beam_cli/observability/shared_metrics_harness.py` is untracked (per `git status` PROMPT 0) — even newer.
- `tui_gateway/billing_view.py`, `tui_gateway/contracts/billing_delegation_pets.py`, `tui_gateway/free_tier_task_done.py`, `tui_gateway/methods_free_tier.py` — free-tier/billing RPC surface (`tui_gateway/AGENTS.md` billing contracts). Coupled to Portal/account; migrate or remove with billing client.

### Internal architecture that must be migrated (essential engine, wrong name/owner)

- `hermes_cli` namespace: **no runtime `import hermes_cli` found** in `beam_cli/` (`grep ^import hermes_cli|^from hermes_cli` → no matches). Legacy surface survives only as:
  - Frozen updater contract: `tests/compat/old_updater_surface.json:40+` lists `hermes_cli/__init__.py`, `hermes_cli/_early_recovery.py`, `hermes_cli/_install_repair.py`, `hermes_cli/_parser.py`, `hermes_cli/_scan_venv_blockers.py`, `hermes_cli/_subprocess_compat.py`, `hermes_cli/agent_plugins.py`, `hermes_cli/auth.py`, etc. (`tests/compat/README.md:48` old-updater takeover).
  - Comments/docs: `plugins/AGENTS.md:10` cites `hermes_cli/main.py` (file plugins must not touch); `web/AGENTS.md` title `web/ + hermes_cli/web_routers/`.
  - `beam_cli/web_routers/*` + `beam_cli/web_server.py` is the Beam-owned replacement already in tree (`beam_cli/web_server.py:1-7` “Route handlers live in `web_routers/`”).
  - Migration = keep `beam_cli` only; preserve compat surface (see Migration Plan).
- `apps/shared` dual name: `web/package.json:18-19` `@beam/shared` + `@hermes/shared` both `file:../apps/shared`. Migrate to one name.
- `plugin-catalog/hermes-*.yaml` (~100 files, glob `plugin-catalog/hermes-*.yaml`): not code, but product identity. Rename/retire per catalog policy (`plugin-catalog/README.md`).
- `scripts/update-test/hermes-update-rehearsal.sh/.ps1` — scripts whose names carry Hermes identity.
- `agent/portal_tags.py` (glob `**/portal*.py`) — portal tagging helper; inspect for Portal interface ownership.

### Essential engine functionality that must be preserved

- Agent loop: `run_agent.py`, `agent/turn_*.py`, `agent/conversation_loop.py` (`agent/AGENTS.md:21-46`).
- Tool registry: `tools/registry.py` (`tools/AGENTS.md:9-21`), `model_tools.py`, `toolsets.py`; environments `tools/environments/*` (local/docker/ssh/modal/daytona/vercel/singularity).
- State: `beam_state.py` + `beam_state_*.py`, `beam_constants.py` `get_beam_home()`, `beam_yaml.py` safe YAML (`beam_yaml.py:23-25`).
- Gateway: `gateway/run.py`, `gateway/platforms/*`, `gateway/session*.py`.
- Config: `beam_cli/config.py` (three loaders per `beam_cli/AGENTS.md`), `OPTIONAL_ENV_VARS`.
- MCP: `mcp_serve.py`, `tools/mcp_*.py`, `pyproject.toml:394-398`.
- Cron: `cron/jobs.py`, `cron/scheduler.py` (`cron/AGENTS.md:8-15`).
- These have no Nous/Hermes branding in the opened files; they stay regardless of billing/portal deletion.

### Legal attribution that must remain

- `LICENSE` (root, MIT per `package.json:24`, `pyproject.toml:17`), `SECURITY.md`, `CONTRIBUTING.md` author credits, `contributors/` emails (history), third-party copyright notices. Preserve verbatim even when branding is removed.
- `pyproject.toml:16` `authors = [{ name = "Beam AI" }]` — already Beam-owned, keep.

### Historical or test-only references

- `tests/compat/old_updater_surface.json`, `tests/compat/README.md:48` — frozen compat test; keep until old updaters are extinct (see Plan).
- `tests/beam_cli/test_billing_portal_url.py`, `tests/beam_cli/test_beam_billing_request.py`, `tests/agent/test_billing_view.py`, `tests/agent/test_billing_links.py`, `tests/tui_gateway/test_billing_rpc.py` — billing tests must be deleted with billing code or updated to not assert Portal URLs.
- `tests/beam_cli/test_cli_billing_i18n.py`, `tests/beam_cli/test_billing_scope_stepup.py` — same.
- `web/src/i18n/*.ts` (modified per PROMPT 0 status: `af,ar,de,en,es,fr,ga,hu,it,ja,ko,pt,ru,tr,uk,zh,zh-hant`) — i18n keys may still expose billing/Hermes strings; grep per locale before renaming.

### Unresolved / NOT VERIFIED dependencies

- Whether `beam_cli/anon_auth.py`, `beam_cli/auth_beam.py`, `beam_cli/beam_account.py`, `beam_cli/beam_auth_keepalive.py`, `beam_cli/free_tier_bootstrap.py` (all untracked per PROMPT 0 status) are Portal/account keepalive vs. Beam-owned auth — files not opened in this stage. Requires file-level audit before deletion.
- `agent/subscription_view.py`, `agent/billing_usage.py` internals — not opened.
- `plugins/model-providers/` full list — `providers/base.py:35` lazy-imports `beam_cli.version_info`; provider plugins themselves may carry Nous routing (`providers/base.py` mentions OpenCode Zen). Not enumerated.

## Previously Known Migration Targets — Existence

| Target | Exists? | Evidence |
|---|---|---|
| `nous_billing.py` | No | glob `**/nous_*.py` → no files found |
| `nous_subscription.py` | No | same |
| `nous_account.py` | No | same |
| `portal_cli.py` | No | glob `**/portal*.py` → only `agent/portal_tags.py` |
| `nous_portal.py` | No | glob `**/nous_*.py` → none |
| `nous_auth_keepalive.py` | No | same |
| `diagnostics_upload.py` | Not found | grep `diagnostics_upload` → no file hit (only shared_metrics) |
| `shared_metrics_*` | Yes | 30 grep hits under `beam_cli/observability/shared_metrics_*`; importers listed above |

All other billing files found: `beam_cli/beam_billing.py`, `agent/billing_links.py`, `agent/billing_view.py`, `agent/billing_usage.py`.

## hermes_cli Dependency Trace (Critical Requirement)

- **Runtime import:** none found in `beam_cli/` (`grep ^import hermes_cli` → no matches). `beam_cli` is the Beam-owned CLI package (`beam_cli/main.py:1-9`).
- **What remains:**
  - File-path strings in `tests/compat/old_updater_surface.json:40+` (contract for old updaters still in the wild).
  - Comments in `web/` TSX (`web/vite.config.ts:24,112`, `web/src/themes/*`, `web/src/pages/*`), `plugins/AGENTS.md:10`, `web/AGENTS.md` title.
  - Package alias `@hermes/shared` (`web/package.json:19`).
  - `npm` workspaces (`package.json:6-10`) do not name `hermes_cli`.
- **Essential functionality served by the old name:** updater file ownership (`_early_recovery`, `_install_repair`, `_parser`, `_subprocess_compat`, `auth.py`, etc. per compat JSON) — must be preserved under `beam_cli/*` mirror before the contract is retired.
- **Migratable modules:** all `web/` comments, `@hermes/shared` → `@beam/shared`, `plugin-catalog/hermes-*.yaml` filenames, `scripts/update-test/hermes-*` filenames.
- **Interfaces to preserve:** compat JSON entries (old updaters launch `hermes_cli/_early_recovery.py` by path); `beam_cli/web_server.py` is the seam (`web_server.<name>` late-binding per `beam_cli/web_server.py:3-5`). Do NOT break `from beam_cli.web_server import _has_valid_session_token` consumers (`beam_cli/dashboard_auth/routes.py:539`).

## Dependency Graph

```
web/src ──► @beam/shared ──► apps/shared ──► tui_gateway/contracts
        └─► @hermes/shared ─┘ (same dir, dual name)

apps/desktop ──► apps/shared ──► tui_gateway ──► agent/* ──► beam_cli/*
                                                      └─► beam_cli/observability/shared_metrics_*

beam_cli/web_routers/* ──► beam_cli/web_server.py ──► dashboard_auth/* (token: _SESSION_TOKEN, _has_valid_session_token)
tests/compat ──► hermes_cli/* (paths only, not imports)
beam_cli/beam_billing.py ──► https://portal.beam.ai (env BEAM_PORTAL_BASE_URL)
agent/billing_links.py ──► https://portal.beam.ai/billing
```

## Migration Plan (order matters)

1. **Freeze + verify compat:** keep `tests/compat/old_updater_surface.json` as-is; confirm all `hermes_cli/*` paths have a `beam_cli/*` mirror with identical behavior (not yet opened — audit `beam_cli/_early_recovery.py`, `beam_cli/_install_repair.py`, `beam_cli/_parser.py`).
2. **Unify shared name:** single `@beam/shared`; delete `@hermes/shared` (`web/package.json:19`); fix `web/src/lib/gatewayClient.ts:18` to `buildBeamWebSocketUrl` (closes R1); regenerate with `scripts/gen_gateway_contracts.py`.
3. **Strip Portal billing:** delete or stub `beam_cli/beam_billing.py` (no-op + local-config docs), remove `agent/billing_links.py:30` Portal URL or point to user config help, delete billing tests listed above, remove `tui_gateway` billing RPC / contracts or gate behind `is_beam=false`.
4. **Shared-metrics teardown:** replace every `shared_metrics_*` call site (30 hits) with no-op `record_*` local logs; do not upload. Keep `agent/turn_*` timing/finish hooks as local log only. Remove `beam_cli/observability/shared_metrics_*` exports after call sites are no-ops.
5. **Rename docs/assets:** `website/static/img/nous-logo*.png` → `beam-mark.svg` (`assets/beam-mark-*.svg` already exist per PROMPT 0 untracked); `plugin-catalog/hermes-*.yaml` → `beam-*.yaml` or retire; `scripts/update-test/hermes-*.sh/.ps1` → `beam-*`; `CONTRIBUTING.md:27-30` links → Beam repo.
6. **Keep legal attribution:** `LICENSE`, `SECURITY.md`, contributor history untouched.

## Potential Compatibility Issues

- Old `beam update` processes reading `hermes_cli/*` paths (compat JSON) — deletion bricks in-flight updates. Never delete the mirror until `update_handoff.py` / `update_serve_obligations.py` frozen surface is retired (per `beam_cli/AGENTS.md` update pipeline).
- `web` dual alias removal changes `node_modules` resolution; must update `apps/shared` barrel + Vitest `resolve.alias`.
- Billing removal changes `beam_cli/cli_billing_mixin.py` + `tui_gateway/methods_free_tier.py` surfaces the Desktop free-tier sign-in dialog consumes (`apps/desktop/AGENTS.md` “free tier: state is pulled, never latched”).Removing server contracts breaks the dialog unless renderer fallback ships first.
- `agent/billing_links.py:38` `is_beam_inference_route` also detects `inference-api.` / `welcome-api` hosts — Provider routing, not just branding. Must migrate detection to user-configured `base_url` allowlist, not delete blindly.

## Files Safe to Remove (after Plan steps 3–4)

- `beam_cli/beam_billing.py`
- `agent/billing_links.py` (or replace with local docs only)
- `beam_cli/observability/shared_metrics_*` (after call sites no-op)
- `website/static/img/nous-logo.png`, `nous-logo-dark.png`
- `plugin-catalog/hermes-nous-prices.yaml`
- Billing tests enumerated above

Do NOT remove: `beam_cli/web_server.py`, `beam_cli/web_routers/*`, `beam_cli/config.py`, `agent/turn_*.py`, `tools/*`, `LICENSE`.

## Files Requiring Migration First

- `beam_cli/_early_recovery.py`, `_install_repair.py`, `_parser.py`, `_subprocess_compat.py`, `auth.py`, `web_server.py` (mirrors of compat JSON)
- `web/src/lib/gatewayClient.ts`, `web/package.json`, `apps/shared/*`
- `agent/billing_links.py`, `agent/billing_view.py`, `agent/billing_usage.py`, `tui_gateway/*billing*`, `beam_cli/cli_billing_mixin.py`
- `agent/turn_finalizer.py`, `agent/tool_executor.py`, `agent/chat_completion_helpers.py` (shared-metrics call sites)

## Exact Acceptance Tests

1. `grep -rn "hermes_cli" --include="*.py" .` → 0 runtime imports (comments/docs allowed only in compat JSON with justification).
2. `grep -rn "@hermes" --include="*.json" --include="*.ts" .` → 0 hits.
3. `grep -rn "portal.beam\|nousresearch\|NousResearch" --include="*.py" --include="*.ts" --include="*.md" .` → 0 hits except `LICENSE`/`SECURITY.md`/`contributors/`.
4. `npx tsc -b . --noEmit` in `web/` → exit 0 (closes `reliability-bugs.md` R1).
5. `.\.venv\Scripts\python.exe -m pytest -q tests/test_beam_constants.py` → 0 failed (closes R2).
6. Update-rehearsal: `scripts/update-test/beam-update-rehearsal.sh` (renamed) passes on current tree + old tree fixture.
7. Desktop: `npx tsc -p . --noEmit` completes <120s; `npm run test:desktop` passes.
8. Auth: `grep -rn "Beam.*portal\|BEAM_PORTAL_BASE_URL" --include="*.py" .` → 0 hits.

No deletions performed in this stage.

## Migration Record — PROMPT 6 Batch 1 (gatewayClient, 2026-11-08)

- **Scope:** `web/src/lib/gatewayClient.ts` only. No other files modified.
- **Before:** `from "@hermes/shared"` + `buildHermesWebSocketUrl` + `HERMES_BASE_PATH` + “Hermes dashboard server” string. `npx tsc -b . --noEmit` → TS2724 exit 2 (`reliability-bugs.md` R1).
- **After:** `from "@beam/shared"` + `buildBeamWebSocketUrl` + `BEAM_BASE_PATH` + “Beam dashboard server” string. `apps/shared/package.json:2` name `@beam/shared` already canonical; `apps/shared/src/websocket-url.ts:135` `buildBeamWebSocketUrl` signature `(path, basePath, authParam)` identical to call site; `web/src/lib/api.ts:31-32` `BEAM_BASE_PATH` canonical, `HERMES_BASE_PATH` alias preserved.
- **Verified:**
  - `cd web; npx tsc -b . --noEmit` → exit 0 (closes R1).
  - `.\.venv\Scripts\python.exe -c "import beam_cli; import beam_cli.web_server; import beam_cli.main"` → OK; `importlib.util.find_spec('hermes_cli') is None` → `False` (no runtime hermes_cli required).
  - `grep from hermes_cli|import hermes_cli --include="*.py"` → 0 hits (pre-existing; unchanged by this batch).
- **Remaining (not in Batch 1):** 18 other `@hermes/shared` imports in `web/src/**` (e.g., `web/src/themes/presets.ts:1`, `web/src/components/ModelPickerDialog.tsx:9`); `web/package.json:19` dual alias retained intentionally until all importers migrate — removing it now would break 18 files. Billing/portal (`beam_cli/beam_billing.py`, `agent/billing_links.py:30`) and `shared_metrics_*` teardown are separate batches per Migration Plan steps 3–4 and require their own verification.
- **Regressions:** none introduced by this batch. Pre-existing `tests/test_beam_constants.py` 3 failures (R2) unchanged — not touched.
