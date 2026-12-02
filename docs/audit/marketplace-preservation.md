# Beam — Marketplace Preservation Audit (Batch 1, investigation only)

> **No application code modified.** Evidence from files actually opened. Live registry calls were **not** executed (no network installs, no user-data writes).

## A. Marketplace Architecture

**Skills Hub (primary marketplace):**

- Facade: `tools/skills_hub.py:1-12` — “hub state management… Owns hub paths, guarded HTTP, index cache, lock file, taps and audit log. Install/uninstall/update live in `skills_hub_install`; index fetch/source router/search in `skills_hub_search`.”
- Paths: `tools/skills_hub.py:55-69` — `SKILLS_DIR` via `get_beam_home()/skills`, `HUB_DIR=.hub`, `LOCK_FILE=.hub/lock.json`, `QUARANTINE_DIR=.hub/quarantine`, `AUDIT_LOG=.hub/audit.log`, `TAPS_FILE=.hub/taps.json`, `INDEX_CACHE_DIR=.hub/index-cache`. Resolved per-call (`__getattr__` at `:72-78`) for profile isolation.
- Models (leaf): `tools/skills_hub_models.py:1-4` imports `httpx`, `beam_yaml as yaml`; `SkillMeta` (`:26-37`: name/description/source/identifier/trust_level builtin|trusted|community), `SkillBundle` (`:40-48`), `_cache_metas/_cached_metas` (`:55-62`), `_memo_json` (`:65-74`), `_get_json` (`:77-80` via `hub()._skills_hub_http_get`).
- Source router: `tools/skills_hub_search.py:17-22` imports `ClawHubSource`, `GitHubSource`, `BeamIndexSource`, `OptionalSkillSource`, `SkillsShSource`, `BrowseShSource`, `LobeHubSource`, `UrlSource`, `WellKnownSkillSource`; `_API_SOURCE_IDS = {"github","skills-sh","clawhub","lobehub","well-known"}` (`:90`); `BEAM_INDEX_URL` (`:27-29`, cached 6h `BEAM_INDEX_TTL`).
- Install: `tools/skills_hub_install.py:1-7` — quarantine staging, symlink/junction checks (`_is_path_redirect` at `:31-35`, `_resolve_lock_install_path` at `:38-57`), `quarantine_bundle` at `:60-80` validates paths before disk write.
- Guard: `tools/skills_guard.py` — `TRUSTED_REPOS`, `_SKILL_IGNORE_FILENAMES = (".skillignore",".clawhubignore")` (`:893-894`), `\.skillignore` is Beam-native (ClawHub compat).
- CLI: `beam_cli/skills_hub.py:1-18` — `Console` UI, `tools.skills_hub`/`skills_guard` lazy import, `_BROWSE_LIMITS`/`_BROWSE_API_LIMITS` (`:30-36`), trust styling (`:49-52`), `/skills` slash command.
- Marketplace facade: `beam_capabilities/marketplace.py:1-10` — lazy re-exports of `beam_cli.plugin_catalog` (`load_catalog`, `search_catalog`, `fetch_live_catalog`, `load_removed_list`, etc.). Docstring: “Catalog admission rules live in `plugin-catalog/README.md`… must stay identical.”

**Plugin catalog (secondary marketplace):**

- `beam_cli/plugin_catalog.py:1-13` — “one YAML file per entry under in-tree `plugin-catalog/`, pinned to exact 40-char commit SHA. Presence IS approval; `removed.yaml` is kill list.” `CATALOG_TIERS = ("official","community")` (`:31`), `CATALOG_CATEGORIES` (`:34`), `LIVE_CATALOG_URL` (`:35`, docs-site JSON), TTLs 6h / 24h stale / 60s failure (`:36-39`), `_MAX_LIVE_BYTES = 2 MiB` (`:41`), `_SHA_RE` 40-hex (`:43`), `_NAME_RE [a-z0-9_-]{1,64}` (`:56`), `IMAGE_HOSTS = ("raw.githubusercontent.com","github.com")` (`:47`), `is_allowed_image_url` (`:51-55` https + GitHub hosts only).
- `get_catalog_dir()` at `plugin_catalog.py:120-122` → `plugin-catalog/`. `entry_from_mapping` validation at `:131-151` (name/repo https/SHA/tier/category).
- `beam_capabilities/marketplace.py:16-49` lazy exports — no logic of its own.

**Desktop API:** `apps/desktop/src/api/skills.ts:105-169` (`/api/skills/hub/official`, `/sources`, `/search`, `/preview`, `/scan`, `/install`, `/uninstall`, `/update`); types at `apps/desktop/src/types/beam.ts:1704-1767` (search/install/scan contracts).

**Execution flow (skills):** `beam_cli/skills_hub.py` (CLI) or `/api/skills/hub/*` → `tools/skills_hub_search.py` router → adapter `.search()` (parallel via beam-index merge) → `SkillMeta` list (cached under `INDEX_CACHE_DIR`, TTL 3600s at `skills_hub.py:42`, Beam index 6h) → `inspect/preview` fetches `SKILL.md` → `fetch()` returns `SkillBundle` (files dict) → `skills_hub_install.quarantine_bundle()` → `skills_guard` scan (`content_hash`, `ScanResult`) → approval (see §E) → copy to `SKILLS_DIR` → `HubLockFile` append (`lock.json`) → audit log. Plugin flow: `load_catalog_live()` (in-tree + live JSON, stale fallback) → `search/filter` → `install` pins `repo#subdir` SHA (`plugin_catalog.py:99-101`) → Python plugin load via `plugins/plugin_loader.py`.

## B. Feature Inventory

| Feature | Status | Evidence |
|---|---|---|
| Skills browse/search (beam-index + per-source fallback) | IMPLEMENTED BUT NOT VERIFIED (code read; no live search executed) | `skills_hub_search.py:17-29`, `beam_cli/skills_hub.py:26-36` |
| Skills inspect/detail | IMPLEMENTED BUT NOT VERIFIED | `WellKnownSkillSource.inspect` at `skills_hub_sources.py:50-59`, `LobeHubSource.inspect` at `:320-323` |
| Skills install (quarantine → scan → approval → copy) | IMPLEMENTED BUT NOT VERIFIED | `skills_hub_install.py:60-80`, `skills_guard.py:893-935` |
| Skills uninstall (lock-file backed) | IMPLEMENTED BUT NOT VERIFIED | `skills_hub_install.py:1-7` docstring; `HubLockFile` in `skills_hub.py` |
| Skills update (hash + upstream check) | IMPLEMENTED BUT NOT VERIFIED | `skills_hub_install.py:1-5` “bundle hashing and upstream update checks” |
| Plugin catalog browse/search/filter | IMPLEMENTED BUT NOT VERIFIED | `plugin_catalog.py:31-56`, `search_catalog` via `beam_capabilities/marketplace.py:27` |
| Plugin install (SHA-pinned git) | IMPLEMENTED BUT NOT VERIFIED | `plugin_catalog.py:99-101`, `entry_from_mapping:131-151` |
| Category/tier filtering | IMPLEMENTED BUT NOT VERIFIED | `CATALOG_CATEGORIES` (`plugin_catalog.py:34`), `CATALOG_TIERS` (`:31`) |
| Error handling (stale cache fallback) | IMPLEMENTED | `skills_hub_search.py:37-79` (beam index stale fallback), `plugin_catalog.py:35-41` live stale/failure TTLs |
| Background sync | PARTIALLY IMPLEMENTED (fetch-on-demand; no daemon syncer found in inspected ranges) | `search`/`load_catalog_live` are on-demand; no `scheduler` reference in `skills_hub*` opened files |

## C. External Registry Inventory

- **ClawHub — IMPLEMENTED BUT NOT VERIFIED:** `tools/skills_hub_clawhub.py:1` `BASE_URL = "https://clawhub.ai/api/v1"` (`:66`), `SOURCE_ID="clawhub"` (`:65`), `CATALOG_WALK_BUDGET_SECONDS=12`, `ZIP_DOWNLOAD_MAX_BYTES=25 MiB` (`:67-71`). Slugs/tiers community (`trust_level="community"`, `:127`). 409 slug-owner conflict handling noted (`:138`). No auth argument in adapter; no API key required. Live call not executed.
- **skills.sh — IMPLEMENTED BUT NOT VERIFIED:** `tools/skills_hub_skillssh.py:1` “catalog via skills.sh, content via GitHub”; `BASE_URL="https://skills.sh"`, `SEARCH_URL=/api/search`, `SITEMAP_INDEX_URL=https://www.skills.sh/sitemap.xml` (`:24-29`), gzip-only header for brotli bug (`:33`), install-command regex `npx skills add` (`:39-43`). Content fetched via `GitHubSource`. No API key; sitemap is public.
- **LobeHub — IMPLEMENTED BUT NOT VERIFIED:** `tools/skills_hub_sources.py:269-329`; `SOURCE_ID="lobehub"`, `INDEX_URL="https://chat-agents.lobehub.com/index.json"` (`:276`), per-agent `GET /{agent_id}.json` (`:329`), JSON→`SKILL.md` conversion (`_convert_to_skill_md`, `:331+`). Data lives in `lobehub/lobe-chat-agents` GitHub. No auth; no API key.
- **GitHub — IMPLEMENTED BUT NOT VERIFIED:** `tools/skills_hub_github.py:1,38-40` `API=https://api.github.com/repos`, taps `openai/skills, anthropics/skills, huggingface/skills, nvidia/skills, voltagent/awesome-agent-skills, garrytan/gstack, minimax-ai/cli` (`:28-32`), `GitHubAuth` priority `GITHUB_TOKEN/GH_TOKEN → gh auth token → GitHub App JWT → unauthenticated 60 req/hr` (`:73-75`). `skills.sh.json` standard fetched at `:590-594`. Optional PAT improves rate limit; not mandatory.
- **Well-known/browse.sh / direct URL — IMPLEMENTED BUT NOT VERIFIED:** `WellKnownSkillSource` (`skills_hub_sources.py:21-80`, `/.well-known/skills/index.json`), `UrlSource`/`BrowseShSource` imported at `skills_hub_search.py:22`. Generic direct-URL and browse.sh adapters exist.
- **Centralized Beam index — IMPLEMENTED BUT NOT VERIFIED:** `BEAM_INDEX_URL` (`skills_hub_search.py:27-29` + `plugin_catalog.py:9-13` “ONE JSON document … without updating”), cached 6h, stale fallback. Requires Beam docs-site hosting (see §G) but is served as static JSON, not a paid API.

No other registries found in inspected files. `MCP` catalog (`optional-mcps/`) is a separate static pattern, not an external API.

## D. Nous/Hermes Dependency Inventory

**Search method:** `grep hermes|nous|Nous|Hermes` in `tools/skills_hub*.py`, `beam_cli/plugin_catalog.py`, `beam_capabilities/marketplace.py`; no runtime Nous/billing/portal calls in marketplace adapters.

- **`hermes_cli` runtime imports in marketplace:** `grep from hermes_cli|import hermes_cli` in `tools/skills_hub*`, `beam_cli/plugin_catalog.py`, `beam_capabilities/marketplace.py` → **0 hits**. The `beam_cli` package is Beam-owned (`beam_cli/__init__.py:1` “Beam CLI”). No migration needed for imports.
- **Nous auth/billing/subscription/Portal in marketplace paths:** none in opened adapter/install/search code. `beam_cli/beam_account.py` Nous types (`NousPortalAccountInfo`, `NousPortalSubscriptionInfo`) are billing/account, not marketplace — out of marketplace scope, already covered by `docs/audit/nous-removal-results.md` Batch 2. Marketplace search/install never reads `beam_billing` or `beam_account`.
- **Historical branding (E — cleanup only, not functional):**
  - `plugin-catalog/hermes-*.yaml` (~100 files, glob `plugin-catalog/hermes-*.yaml`); `plugin-catalog/hermes-nous-prices.yaml:1-2` (`Adolanium/hermes-nous-prices`).
  - `plugin-catalog/accent-picker.yaml:2`, `claude-subscription-directsdk.yaml:2`, `blender.yaml:2`, `hermes-memory-wiki.yaml:2` — `repo: "https://github.com/NousResearch/hermes-agent"` (old fork remote; community metadata, not code dependency).
  - `tools/skills_guard.py:893-894` `.clawhubignore` honoring (compat, not ownership).
  - `tools/skills_hub_models.py:31` `source: str  # "official","github","clawhub","lobehub"` — generic source ids, no Nous.

**Classification per task §3:**
- **A. Independent, remain unchanged:** skills hub adapters, guard, quarantine, lock file, index cache, plugin catalog loader, facade `beam_capabilities/marketplace.py`.
- **B. Hermes-internals to migrate:** none found in marketplace imports; prior Batch 1 already migrated `@hermes/shared` → `@beam/shared` (`web/src/lib/gatewayClient.ts`) — marketplace adapters never used it.
- **C. Unnecessary Nous infrastructure:** none required by marketplace (see §G).
- **D. External registries to preserve:** ClawHub, skills.sh, LobeHub, GitHub, well-known, beam-index (all A/B/C/D/E above).
- **E. Branding cleanup:** catalog YAML filenames/URLs, comments, contributor emails, website logos (separate batch; do not rename now).

## E. Security Findings

- **F-M1 (Low, missing controls):** Community sources are community-trust with no signature at fetch time. ClawHub docstring (`skills_hub_clawhub.py:62-63`) explicitly warns “ClawHavoc incident (341 malicious skills, Feb 2026) showed their vetting is insufficient.” Mitigations present: quarantine (`skills_hub_install.py:60-70`), path validation (`_validate_bundle_rel_path`, `_validate_skill_name`), symlink checks (`:31-57`), `skills_guard` scan. No commit-hash pinning for ClawHub/LobeHub downloads (ZIP/file fetch at latest version) — update drift possible. **Action:** pin `latest_version` into lock file (already present) and verify hash on update; surface trust level in UI (`beam_cli/skills_hub.py:49-52` already does). **Verification:** code read; no exploit executed.
- **F-M2 (Low):** Plugin images restricted to GitHub hosts (`plugin_catalog.py:47-55`), SHA pinned 40-hex (`:43`), `removed.yaml` kill list (`:4-7`). Good. But error messages on invalid entries are log-only (`entry_from_mapping:133-151` returns `None` + warning) — a malformed catalog entry fails silently (see §F).
- **F-M3 (Low):** `skills_hub_github.py:66-70` handles `403 X-RateLimit-Remaining=0` / `429`. `skills_hub_clawhub.py:67-71` has catalog walk budget 12s + ZIP caps 25 MiB / 64 KiB chunks. May be insufficient for 50k+ skill catalogs (partial results possible). No evidence of unbounded download.
- **Verified protections:** `skills_guard.py:894` ignore-file handling, `skills_hub_install.py:38-57` traversal/symlink refusal, `plugin_catalog.py:108` `requires_beam` duplicated key is a catalog data bug (see §F), `web` host/WebSocket guards (`beam_cli/web_server.py` — out of marketplace scope but protects `/api/skills/hub/*`).

No confirmed exploitable vulnerability traced (no sink reached by untrusted catalog content in inspected ranges).

## F. Reliability Findings

- **F-R1 (Low):** `beam_cli/plugin_catalog.py:108` — `to_dict` repeats `"requires_beam": self.requires_beam or self.requires_beam` twice, second key clobbers first (likely `requires_nous` or similar lost). No crash, but capability gating data is wrong. **Action:** fix key (read full dataclass first). **Verification:** code read.
- **F-R2 (Low):** Offline/browsing UX — beam-index fallback to stale cache (`skills_hub_search.py:37-79`) is good; plugin live fallback reuses cache “regardless of age” then in-tree (`plugin_catalog.py:9-13`). Concurrent install race not inspected (`HubLockFile` lock contention unknown). Not verified live.
- **F-R3 (Low):** Empty/error states for hub UI not inspected in this batch (Rich table in `beam_cli/skills_hub.py`; Desktop `/api/skills/hub/search` error path not read). Included as REMAINING for next batch.

## G. Cost and Infrastructure Assessment

- **Beam-operated mandatory servers:** none required for skills hub. Beam index is static JSON hosted on the docs site (`BEAM_INDEX_URL` in `skills_hub_search.py:27`, `LIVE_CATALOG_URL` in `plugin_catalog.py:35`). No API keys, no subscription check, no hosted sync daemon in inspected code. Provider integrations (OpenAI, Anthropic, etc.) use direct APIs via `GitHubAuth`/`truststore`-backed HTTP, not Beam cloud.
- **Paid catalog APIs:** none; all sources are public HTTP (ClawHub public API, GitHub public REST, skills.sh sitemap, LobeHub public JSON, well-known public index). GitHub rate limit (60/hr unauthenticated) is the only operational ceiling — optional `GITHUB_TOKEN` documented (`skills_hub_github.py:73-75`).
- **Local-first opportunities (already present):** `INDEX_CACHE_DIR` (`skills_hub.py:65`), `index-cache/beam-index.json` (`skills_hub_search.py:32-34`), `lobehub_index` memo (`skills_hub_sources.py:326`), detached `LIVE_CATALOG_MAX_STALE_SECONDS`, fixture env `BEAM_DEV_CREDITS_FIXTURE` (billing only, not marketplace). Offline browsing works via stale-cache fallback; no new hosting recommended.

## H. Preservation Plan

Retain unchanged: all of `tools/skills_hub*.py`, `tools/skills_guard.py`, `tools/skills_hub_sources.py`, `beam_cli/skills_hub.py`, `beam_cli/plugin_catalog.py`, `beam_cli/plugin_catalog_presence.py`, `beam_capabilities/marketplace.py`, `optional-skills/`, `skills/`, `plugin-catalog/` (contents), `optional-mcps/`, `tests/tools/test_skills_hub*.py`, Desktop `/api/skills/hub/*` router. Protect in every future batch: do not edit these without a dedicated marketplace batch.

## I. Migration Plan (independent operation)

Marketplace is already Beam-owned (`tools.*`, `beam_cli.*`, `beam_capabilities.*`). No `hermes_cli` import to migrate. Remaining independence work is branding/filename only:

1. Rename `plugin-catalog/hermes-*.yaml` → `beam-*.yaml` (catalog key rename requires `removed.yaml` entries + `entry_from_mapping` `name` migration — do after G1).
2. Re-point `repo: https://github.com/NousResearch/hermes-agent` entries (`accent-picker`, `blender`, etc.) to Beam-owned repos or mark community upstream.
3. Add SHA-pinning for ClawHub/LobeHub ZIP fetches (F-M1) and surface `trust_level` warnings in Desktop UI.

## J. Recommended Remediation Batches

- **Batch 1 (this audit):** investigation only — done.
- **Batch 2:** fix `plugin_catalog.py:108` duplicate `requires_beam` key; add GitHub/clawhub rate-limit UI hint.
- **Batch 3:** ClawHub/LobeHub version pinning + update-verification (extends `HubLockFile`).
- **Batch 4:** catalog branding rename (`hermes-*.yaml` → `beam-*.yaml`) with `removed.yaml` entries; verify `plugin-catalog/README.md` admission rules stay identical.

## Finding Summary

| ID | Severity | File:Line | Verification |
|---|---|---|---|
| F-M1 | Low | `skills_hub_clawhub.py:62-71`, `skills_hub_install.py:60-80` | Code read; no live exploit |
| F-M2 | Low | `plugin_catalog.py:47-55`, `:131-151` | Code read |
| F-M3 | Low | `skills_hub_github.py:66-70`, `skills_hub_clawhub.py:67-71` | Code read |
| F-R1 | Low | `plugin_catalog.py:108` | Code read (visible duplicate) |
| F-R2/R3 | Low | `skills_hub_search.py:37-79`, `beam_cli/skills_hub.py` | Not verified live |

No Critical/High findings. All features listed as IMPLEMENTED BUT NOT VERIFIED (code inspected; live registries not called). No `hermes_cli` runtime dependency in marketplace code found.
