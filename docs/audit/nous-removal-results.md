# Beam — Nous Removal Results (PROMPT 7)

> Removal pass. No code deleted beyond Batch 1 below. Small, reversible changes only. Independent-provider billing links preserved.

## Batch 1 — Completed (this pass)

**Change:** `beam_cli/beam_billing.py` rewritten as local stub (55 lines).

**Before:** HTTP client with `import json, os, urllib.request, urllib.error`; `_portal_base()` returning `os.environ.get("BEAM_PORTAL_BASE_URL") or "https://portal.beam.ai"` (`beam_billing.py:27-28`); `_resolve_token_and_base()` importing `beam_cli.auth.resolve_beam_access_token`; `_request()` doing `urllib.request.urlopen` to `base + path` with `Authorization: Bearer` (`:68-116`); endpoint functions `get_billing_state` → `GET /api/billing/state`, `get_charge_status`, `post_subscription_preview/change`.

**After:** module docstring “Beam billing — local stub (no remote Portal)”; imports removed (`json`, `os`, `urllib`); `_portal_base`, `_absolutize_portal_url`, `_resolve_token_and_base`, `_request` deleted; exception hierarchy `BillingError/BillingAuthError/BillingSessionRevoked/BillingRateLimited/BillingRemoteSpendingRevoked` preserved (lines 13-40) so `tui_gateway/methods_session.py:221` `from beam_cli.beam_billing import BillingError` still resolves; all endpoint functions raise local `BillingError("Beam portal billing removed — use independent provider billing in config")` with `portal_url=None`; zero network calls.

**Why preserve exceptions:** `tui_gateway/methods_session.py:218-229` `_billing_call` catches `BillingError` to serialize envelope; `BillingError = ()` fallback on `ImportError` would downgrade typed errors to generic. Keeping the classes migrates the capability to a local contract instead of deleting it.

**Verification (executed):**
- `.\.venv\Scripts\python.exe -c "from beam_cli.beam_billing import BillingError"` → `import OK`, exit 0.
- `.\.venv\Scripts\python.exe -c "import tui_gateway.methods_session"` → `tui_gateway import OK`.
- `.\.venv\Scripts\python.exe -m pytest -q tests/agent/test_billing_links.py` → `2 passed` (independent-provider links intact: `agent/billing_links.py:16-29` OpenAI/Anthropic/Google/etc. untouched).
- Network check: `grep portal.beam beam_cli/beam_billing.py` → 0 hits (was 1 at old `:28`).

**Regressions (expected, recorded):**
- `tests/beam_cli/test_beam_billing_request.py` — `6 failed` (`AttributeError: module 'beam_cli.beam_billing' has no attribute '_resolve_token_and_base'`, plus 401/403/429/404 mapping tests expecting HTTP). These tests exercise the removed HTTP client; they are obsolete and require test-file cleanup (next batch).
- `tests/beam_cli/test_billing_portal_url.py` — collection `ImportError: cannot import name '_absolutize_portal_url'`. Same category.
- No regression in `tests/agent/test_billing_links.py` (2 passed) or `tests/test_beam_constants.py` (pre-existing 3 failures unchanged, see PROMPT 4 R2).

## Remaining Scope (not removed in Batch 1)

Do NOT claim PROMPT 7 complete. The following were inspected but left intact to avoid large rewrite / breaking the failing tests above in one stroke:

- `agent/billing_links.py:30` `"beam": ("Beam", "https://portal.beam.ai/billing")` and `is_beam_inference_route` (`:33-38`) plus `build_billing_block` Beam branch (`:42-43`). Provider-agnostic links for independent providers (`openai`, `anthropic`, `google`, `xai`, `openrouter`, `deepseek`, `mistral`, `cohere`, `groq`, `together`, `fireworks`, `azure`, `bedrock` at `:16-29`) are ESSENTIAL and preserved. Removing the `beam` row breaks `tests/agent/test_billing_links.py:15` (`assert is_beam_inference_route("beam","") is True`) and changes `agent/conversation_loop.py:576-587` billing fallback text. Batch 2 must update that test + `conversation_loop` together.
- `agent/billing_view.py`, `agent/billing_usage.py`, `agent/subscription_view.py` — view models (`paid_service_access_info`, `monthly_credits`, `portal_url` field) that fail open (`agent/billing_view.py:4-5` “Fail open… never crash”). No network code in opened ranges; deleting them would break `tui_gateway` billing RPC/contracts (`tui_gateway/contracts/billing_delegation_pets.py`, `methods_free_tier.py`). Requires contract migration first.
- `beam_cli/observability/shared_metrics_*` — grep showed 30 hits, but `beam_cli/observability/shared_metrics_harness.py:1-9` is already “telemetry-free build… Every entry point here is an inert no-op”. No further removal needed beyond documenting it as local-only.
- `tests/beam_cli/test_beam_billing_request.py`, `tests/beam_cli/test_billing_portal_url.py` — obsolete HTTP-client tests. Profile as deletion candidates once exception-contract tests are separated from network tests.
- `website/static/img/nous-logo*.png`, `plugin-catalog/hermes-*.yaml`, `scripts/update-test/hermes-*`, `CONTRIBUTING.md` Nous links — branding/assets, not runtime infrastructure; rename batches per `docs/audit/nous-hermes-elimination.md` Migration Plan steps 5–6.

## Data Migration

No config/storage migration in Batch 1. `BEAM_PORTAL_BASE_URL` env var is no longer read (removed from `beam_billing.py`). Existing `config.yaml` / `.env` / `state.db` untouched; old data preserved. Future Batch 2 must inspect `agent/billing_usage.py:5` `NousPortalAccountInfo` schema before deleting that field; migration if needed is idempotent cache invalidation (fail-open → `available=False`), not data deletion.

## Acceptance (Batch 1)

- ✅ Beam imports without Nous credentials: `beam_cli` + `tui_gateway` import OK; `beam_billing` performs zero network calls.
- ✅ No hidden Portal requirement in Batch 1 file: no `portal.beam.ai`, no `BEAM_PORTAL_BASE_URL`, no `Authorization: Bearer` construction in `beam_billing.py`.
- ✅ Independent provider auth intact: `tests/agent/test_billing_links.py` 2 passed; `agent/billing_links.py` independent entries untouched.
- ⚠️ Full acceptance NOT met: `beam` billing link, subscription view models, and obsolete billing tests remain. See Remaining Scope — do not mark PROMPT 7 complete.

---

## Batch 2 — Remaining Billing and Portal Infrastructure (this pass)

**Git status check (before editing):** `git status --short` shows 100+ pre-existing user modifications (e.g., `M agent/billing_usage.py`, `M agent/billing_view.py`, `M web/src/lib/gatewayClient.ts`) plus untracked `?? agent/billing_links.py`, `?? agent/subscription_view.py`, `?? beam_cli/beam_billing.py`, `?? tests/beam_cli/test_beam_billing_request.py`. No files overwritten outside Batch 2 scope. `tests/test_beam_constants.py` not modified.

**Files inspected:**
- `agent/billing_links.py` (51 lines) — provider-agnostic links + `is_beam_inference_route` + Beam block branch.
- `agent/billing_view.py` (1-80) — `BillingState`/subscription view model, fail-open (`:4-5` “Fail open… never crash”).
- `agent/billing_usage.py` (1-204) — `UsageModel` from `NousPortalAccountInfo.paid_service_access_info` (`:5-7`), `beam_logged_in()` / `fetch_beam_account()` → `agent.account_usage._fetch_portal_account` → `beam_cli.beam_account.get_beam_portal_account_info` (daemon-pool, timeout-bounded; `_fetch_beam_account_info` at `beam_account.py:82-83` already `return None` stub, no network).
- `agent/subscription_view.py` (1-159) — `SubscriptionState`/`subscription_state_from_payload` view model, no network.
- `agent/portal_tags.py` (1-87) — `beam_portal_tags()` at `:85-87` already `return []` (neutralized). Affinity scope (`get/set_affinity_scope`) still used by `agent/auxiliary_client.py`, `agent/opencode_affinity.py`, `plugins/model-providers/openrouter/__init__.py:6` for OpenRouter/xAI sticky routing — preserved.
- `beam_cli/beam_account.py` (1-183) — `NousPortalAccountInfo` dataclasses, `get_beam_portal_account_info` (`:92-160`) JWT-offline + stub fetch, `beam_portal_topup_url` (`:162-166`) hardcoded `https://portal.beam.ai`.
- `beam_cli/auth_beam.py` (1-99) — `DEFAULT_BEAM_INFERENCE_URL/PORTAL_URL` = `https://inference-api.beam.ai/v1` / `https://portal.beam.ai` (`:5-6`), `_beam_portal_env_override` / `_beam_inference_env_override` reading `BEAM_PORTAL_BASE_URL` / `BEAM_INFERENCE_BASE_URL` (`:15-19`), `_beam_effective_routing` (`:21-26`).
- `beam_cli/auth_constants.py:55-56` — `DEFAULT_BEAM_PORTAL_URL = ""`, `DEFAULT_BEAM_INFERENCE_URL = ""` (already empty; canonical). `beam_cli/auth.py:75-77` imports from `auth_constants` (empty), not `auth_beam`.
- `tests/beam_cli/test_beam_billing_request.py` (188 lines) + `tests/beam_cli/test_billing_portal_url.py` (42 lines) — HTTP-client tests (401 refresh, 403/429 mapping, token cache, portal URL absolutize). `tests/agent/test_billing_links.py:14-17` — `is_beam("beam") is True`, `is_beam("","docs/") is True`.

**Files modified:**
- `agent/billing_links.py` — deleted `_KNOWN["beam"]` (`:30`), `is_beam_inference_route` now `return False` (name kept for import compat), deleted `build_billing_block` early Beam-portal return. Independent providers (`openai`…`bedrock`, `:16-29`) untouched → `build_billing_block("openai")` still `OpenAI https://platform.openai.com/settings/organization/billing`, verified.
- `beam_cli/auth_beam.py` — `DEFAULT_BEAM_INFERENCE_URL = ""`, `DEFAULT_BEAM_PORTAL_URL = ""` (now matches `auth_constants.py:55-56`). Env-var readers (`BEAM_PORTAL_BASE_URL`, `BEAM_INFERENCE_BASE_URL` at `:15-19`) retained for operator self-hosted routing; no mandatory hosted default.
- `beam_cli/beam_account.py` — `beam_portal_topup_url` default base `(portal_base_url or "")` (was `or "https://portal.beam.ai"`).
- `tests/agent/test_billing_links.py` — `is_beam` expectations flipped to `False` for `"beam"` and `"docs/"` (independent-provider test unchanged).
- `tests/beam_cli/test_beam_billing_request.py` — rewritten (not deleted): 5 local-contract tests (raise without network, exception hierarchy, no `urllib`/`_request`/`_portal_base` attrs).
- `tests/beam_cli/test_billing_portal_url.py` — rewritten: 2 tests (raises with `portal_url is None`, no `_absolutize_portal_url`/`_raise_for_error`).

**Files removed:** none (per “do not blindly delete test files”; obsolete HTTP tests replaced, not deleted).

**Not modified:** marketplace (skills/plugin/manifests per §5 — untouched), `agent/portal_tags.py` (already neutralized `return []`), `agent/billing_view.py` / `billing_usage.py` / `subscription_view.py` view models (fail-open, no network in inspected ranges; importers are tests only per grep — `test_tui_gateway_server.py:20507`, `test_billing_rpc.py:17`, `test_subscription_view.py:12` — no production importer found, so they are dead weight but retained until UI/RPC contracts migrated; deleting them now would break `tui_gateway` billing RPC imports).

**Verification (executed):**
- `.\.venv\Scripts\python.exe -m pytest -q tests/beam_cli/test_beam_billing_request.py tests/beam_cli/test_billing_portal_url.py tests/agent/test_billing_links.py` → `9 passed in 4.30s`.
- `.\.venv\Scripts\python.exe -c "import beam_cli.beam_billing; import beam_cli.beam_account; import beam_cli.auth_beam; import agent.billing_links"` → `imports OK`.
- Portal refs in affected paths: `Select-String portal.beam` on the 4 edited files → 0 hits; remaining `BEAM_PORTAL_BASE_URL` only as optional env override in `auth_beam.py:19` (no default host).
- Provider integration: `build_billing_block("openai")` → `OpenAI https://platform.openai.com/...`; `is_beam("beam")` / `is_beam("openai")` → `False`.
- `tests/test_beam_constants.py` untouched; baseline 3 failures preserved (PROMPT 4 R2, unrelated to Batch 2).

**Unresolved risks / remaining for next batch:**
- `agent/billing_view.py`, `billing_usage.py`, `subscription_view.py` view models still parse Portal-shaped payloads (`NousPortalAccountInfo`, `subscription.monthly_credits`) and expose `portal_url` fields. No network, but stale contract. Next batch must migrate `tui_gateway` billing RPC (`methods_session.py:_billing_call`, `methods_free_tier.py`) off these models before deleting them.
- `beam_cli/beam_account.py` `NousPortalAccountInfo` dataclass names still say “Nous”/“Portal” (cosmetic; local JWT parsing only, no network). Rename is a breaking import change — do after RPC migration.
- `beam_cli/auth_beam.py` `BEAM_PORTAL_BASE_URL` / `BEAM_INFERENCE_BASE_URL` env readers retained for self-hosted use; if policy requires zero env vars, delete `_beam_portal_env_override`/`_beam_inference_env_override` next (check `agent/auxiliary_client.py:2369` `BEAM_INFERENCE_BASE_URL` read).
- `agent/billing_links.py` `BillingBlock.is_beam` field still exists (always False now) — remove field after `conversation_loop.py` callers drop it.
- Obsolete docs: `CONTRIBUTING.md` Nous links, `website/static/img/nous-logo*`, `plugin-catalog/hermes-*.yaml` — branding batches only, marketplace protected per §5.

**Acceptance (Batch 2):** Beam imports and provider billing links work without Nous credentials/services in all edited paths; no hosted Portal URL constructed. Full PROMPT 7 NOT claimed complete — view models + RPC + branding remain. STOP after Batch 2.
