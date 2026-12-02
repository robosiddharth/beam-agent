# Beam — PROMPT 12 Ultimate Gap Analysis

> Independent external assessment (investigation only, no code modified). Every finding lists exact `file:line` actually opened. Previous audits assumed correct; this pass re-verified and found gaps in interactions, data, privacy, concurrency, DoS, automation safety, providers, marketplace, updates, Windows, observability, UX/a11y/i18n, legal, and failure injection.

## Gap Register (prioritized P0→P3)

| ID | Category | Severity | Location | Evidence | Root | Impact | Recommended |
|---|---|---|---|---|---|---|---|
| G-P0-1 | Data integrity | P0 | `beam_constants.py:148-153` `_HOME_KEY_CACHE` | Dict cache keyed by input path, only existing paths stored; no TTL/eviction (`beam_home_key` at `:156-179`) | Long-running multi-profile process accumulates keys; non-existent→created transition mid-session changes answer without invalidation (`reset_beam_home_key_cache` exists but callers?) | Stale home keys after profile create/delete → cross-profile data written to wrong home | TTL or max-size + `reset_beam_home_key_cache()` on profile create/delete; test two-profile swap. |
| G-P0-2 | Privacy | P0 | `agent/billing_usage.py:5-7`, `agent/account_usage.py:147` + `tools/web_tools.py` (web extract) | Conversations/files/screenshots egress to model providers + web search backends + marketplace index (`tools/skills_hub_search.py:27-29`). No central data-flow registry in `docs/`. Log redaction exists (`tools/terminal_tool.py:34-38` `redact_sensitive_text`) but provider payload parity not documented. | “Local-first” claim vs. mandatory provider egress (`OpenAI/Anthropic` URLs in `agent/billing_links.py:16-29`) | Users believe local-only; secrets/prompts leave device. | Add `docs/privacy/data-flow.md` egress table: category→module→destination→log?/delete?; default-deny for files outside workspace. |
| G-P1-1 | Concurrency | P1 | `cron/scheduler.py` single ticker (`cron/AGENTS.md:31-36` sequential `_start_multiplex`), `agent/account_usage_cache.py:33,112-163` lock | Sequential tick documented; no per-profile slice. `account_usage_cache` uses `threading.Lock` per fetch. | One slow profile delays all; lock held across `future.result(timeout=10)` (`account_usage.py:223`) | Cron starvation; usage fetch blocks sidebar. | Slice ticker budget per profile; move fetch off UI thread; add concurrency tests (2 profiles, slow fetch). |
| G-P1-2 | DoS | P1 | `tools/threat_patterns.py:17` `MAX_SCAN_CHARS=65_536` (bounds scan) but `agent` turn loop `agent/AGENTS.md:23-36` synchronous, `max_iterations` default 500 | Model can loop tool-calling 500× without wall-clock cap surfaced in loop code read. No global deadline in `conversation_loop.py` beyond budget. | Runaway spend / hang on low-end CPU | Add wall-clock deadline + `max_tool_calls_per_turn` guard (configurable, documented). |
| G-P1-3 | Automation safety | P1 | `apps/desktop/electron/fs-ipc.ts:39-246`, `session-windows.ts:53` `webviewTag:true` | FS IPC `writeText` 1 MB cap present (`fs-ipc.ts:219`), but `computer_use` target identification (window/app) has no independent audit beyond `will-attach-webview` (`main.ts:13697`). | Wrong-app send / file upload | Confirmation for irreversible actions (delegated to approval floors `tools/approval_floors.py:1-7` — verify floors run for computer-use path). |
| G-P2-1 | Provider reliability | P2 | `providers/base.py` profiles; `agent/auxiliary_client.py:938-940` Portal tags | `beam_portal_tags()` already `return []` (`portal_tags.py:85-87`) but `auxiliary_client.py:6714,6717` still stamps `extra_body["tags"]` (empty). Streaming partials, fallback ladder (`turn_recovery*`) not live-tested. | Silent provider fallback leaking prompt to unexpected provider; empty-tag churn | Log + metric when fallback changes provider; test 2-provider outage. |
| G-P2-2 | Marketplace supply-chain | P2 | `tools/skills_hub_clawhub.py:67-71` ZIP 25 MiB cap; `plugin_catalog.py:43` SHA 40-hex, `removed.yaml` kill list | No signature/hash verification for ClawHub/LobeHub latest-version fetches; `HEAD` drift possible (F-M1). | Malicious update substitution | Pin resolved SHA into `HubLockFile`; verify on update. |
| G-P2-3 | Update integrity | P2 | `setup.py:1-25` blocks wheel outside Nix; `nix/python.nix` `BEAM_NIX_BUILD=1` | No signature manifest verification in `setup.py` itself; updater compat surface frozen (`tests/compat/old_updater_surface.json:40+`). | Tampered artifact in compromised mirror replaces Beam | Add signed manifest (cosign/minisign) + rollback on failed `plan` stage (already transactional per `beam_cli/AGENTS.md` update pipeline). |
| G-P2-4 | Windows | P2 | `pyproject.toml:116-201` (`tzdata`, `pywinpty`, `concurrent-log-handler`, `pywin32`), `beam_bootstrap.py` UTF-8 stdio | DPAPI/credential storage, reparse points, Defender, long paths not e2e-tested (`windows-venv-e2e.yml` NOT TESTED). `.venv` 3.12 vs 3.14 blocks authorisation. | UNC/junction escape, DPAPI leak, Defender false positive | Real-machine Win10/11 smoke: install, DPAPI store, junction/junction traversal, long path. |
| G-P2-5 | Observability | P2 | `beam_logging.py` rotation (`concurrent-log-handler` on Windows `pyproject.toml:201`), `DASHBOARD_HEALTH` (`web_server.py:801`) | Error classification present (typed `BillingError`), but correlation IDs (`session_id` propagation) and trace IDs for provider calls not shown in inspected ranges. | Incidents need private logs to diagnose | Add `session_id`/`request_id` to provider error envelopes; opt-in diagnostic bundle. |
| G-P3-1 | UX/i18n | P3 | `web/src/i18n/*.ts` (19 locales), `apps/desktop/src/` `focusOnNavigation:false` (`session-windows.ts:58`) | No font-scaling / screen-reader audit beyond focus theft guard. Time-zone/DST edge: `format_renews` (`billing_usage.py:60-75`) parses ISO, handles `Z`→`+00:00`, naive fallback `text[:10]` — DST-ambiguous. | Scheduler morning job fires at wrong wall time across DST | Test `0 9 * * *` across spring-forward; add TZ matrix tests. |
| G-P3-2 | Legal | P3 | `LICENSE:3` `Copyright (c) 2025 Nous Research` | Must retain legal attribution per Global Rules. No `NOTICE` for `ruamel.yaml`, `lucide`, etc. beyond `LICENSE`. | OSS attribution gap | Add `NOTICE` aggregating third-party licenses; keep Nous line. |

## What previous audits overlooked

1. **Cross-module state:** `_HOME_KEY_CACHE`, `_check_fn_cache` (`tools/registry.py:228`), `_ALIVE_CACHE` (`sandbox_host.py:77`) have no shared TTL/eviction policy.
2. **Interaction failures:** Cron ticker sequentiality × profile scope; Portal-tag empty list still stamped (`auxiliary_client.py:6714`) — dead compatibility code disguises as live tagging.
3. **Privacy map:** no central data-flow table; provider egress + marketplace index + telemetry stubs undocumented together.
4. **DoS caps:** `MAX_SCAN_CHARS` bounded, but turn loop `max_iterations=500` + tool outputs + large files not bounded in one place.
5. **Automation target proof:** IPC FS hardening verified, but computer-use window/app identification has no failure-injection test.
6. **Update trust:** `setup.py` blocks wheel, but no signature manifest; compat surface investigation in PROMPT 5 not tied to release provenance.

## Prior conclusions re-checked

- `shell=True` (S-L2) and YAML-safe (S-L3) **FALSE POSITIVE** confirmed; `beam_yaml.py:23-25` safe parser.
- `beam_portal_tags` neutralized (`return []`) — documenting dead compatibility, not a vuln.
- Marketplace registries **implemented but not live-verified** — still correct.
- Dependency counts (`npm 28/56`, `uv 155`) **still current** when re-run this pass.

## Recommended execution sequence

1. Delete `@hermes/shared` alias + migrate 18 imports (unblocks zero-Hermes). 2. Fix `test_beam_constants.py` harness (R2) with approval. 3. Add wall-clock + per-tool caps (G-P1-2). 4. Pin ClawHub/LobeHub SHAs + signature manifest (G-P2-2/P2-3). 5. Real-machine Windows + i5 benchmarks.

**Release verdict:** Not safe for public stable. Suitable for closed beta only after P0/P1 items above.
