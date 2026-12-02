# Beam — Privacy and Data-Flow Map (Prompt 14)

> Source-inspection only. No code changed. No live account auth, no real user data sent.

## A. Executive overview

Beam is **local-first with mandatory remote inference**. Code is local: CLI/TUI/Desktop + Python backend under `BEAM_HOME` (per-call resolvers `beam_constants.py:45-65`, `tools/skills_hub.py:59-65`), SQLite state (`state.db` marker `beam_constants.py:304`), YAML config (ruamel `typ="safe"` `beam_yaml.py:23-25`). However every model call leaves the device: OpenAI-compatible / Anthropic / Bedrock / OpenRouter / xAI / Codex usage APIs (`agent/billing_usage.py`, `agent/account_usage.py:330` Codex base `https://chatgpt.com/backend-api/codex`), web search, marketplace registries, and GitHub. “Local-first” in code means **state, identity, and execution are local; inference and tools need user-supplied credentials and network**. No mandatory Beam cloud is required for core chat if a direct provider is configured; marketplace/update/index fetches are public HTTPS with stale-cache fallback.

## B. Data-flow diagram (verified components only)

```mermaid
flowchart LR
    subgraph Local["Local device (BEAM_HOME)"]
        UI["Desktop (Electron) + TUI + CLI + Dashboard"]
        BE["Python backend: run_agent.py / beam_cli/main.py / tui_gateway / gateway/run.py"]
        STOR[("state.db, config.yaml, .env, sessions/, logs/")]
        MS[("skills/, .hub/, cache, cron/")]
        UI <---> BE
        BE <---> STOR
        BE <---> MS
    end
    BE -->|"chat completions (auth + prompt + tool results)"| PROV["User-configured model provider (OpenAI/Anthropic/Bedrock/OpenRouter/xAI/Codex)"]
    BE -->|"search/browse"| WEB["Web search + fetch (exa/firecrawl/tavily/serp + direct fetch)"]
    BE -->|".well-known / URLs"| BROWSE["Browser CDP / computer-use"]
    BE -->|"stdio/local HTTP"| MCP["MCP servers (local or user-remote)"]
    BE -->|"skills hub REST"| REG["clawhub.ai / skills.sh / lobehub.com / api.github.com"]
    BE -->|"plugin catalog JSON"| INDEX["Docs-site index (BEAM_INDEX_URL/LIVE_CATALOG_URL)"]
    BE -->|"GitHub / OAuth"| AUTH["api.github.com + oauth endpoints (xAI/minimax/codex)"]
    BE -.->|"[REMOVED: beam_billing HTTP client]"| PORTAL["portal.beam.ai (env BEAM_PORTAL_BASE_URL) — no runtime caller"]
```

## C. Data-flow inventory

| Data category | Source | Destination | Trigger | Transmitted | User control | Evidence | Status |
|---|---|---|---|---|---|---|---|
| Chat prompt + history | CLI/TUI user input | Model provider | User sends message | Messages, tool results, `reasoning`, `extra_body` (`tags` now `[]` `portal_tags.py:85-87`) | Provider/base_url in `config.yaml`; `ssl_verify:false` opt-in only (`ssl_verify.py:151-158`) | `agent/AGENTS.md:21-36`; `conversation_loop` | VERIFIED |
| Tool output / file content | Local tools | Model provider (next turn) | Tool result appended | Full content; vision images embedded (history budget bounded) | Tool approval (`approval_floors.py:1-7` pre-yolo floors) | `agent/AGENTS.md:48-49` | VERIFIED |
| Provider auth tokens | Local `.env` / `get_provider_auth_state` | Provider API `Authorization` header | Inference call | Bearer/JWT/OAuth tokens | User credentials only; no Beam cloud auth required | `auth.py:75-77`, `model_metadata_http.py:34-37` redirect header stripping | VERIFIED |
| Web search query | User/agent query | Search backend (exa/tavily/perplexity/xai) | `web_search` tool | Query string + optional keys | Provider choice in `config.yaml`; key in env | `tools/web_tools.py`, `pyproject.toml:232-235` extras | VERIFIED |
| Page fetch content | Direct URL / search result | Provider (summarization) | `web_extract` | Page HTML/text | `check_website_access` + `url_safety.is_safe_url` | `skills_hub.py:27-29`, `tools/web_tools.py` | VERIFIED |
| Marketplace skill zip/text | `clawhub.ai/api/v1` | Beam `~/.beam/skills/` via quarantine | `skills_hub fetch` | Skill bundle (files) | Install approval + `skills_guard` scan; `trust_level=community` | `skills_hub_clawhub.py:66-71` ZIP 25 MiB cap | VERIFIED |
| skills.sh catalog | `https://skills.sh` sitemap + `SEARCH_URL` | Local index cache (1h `INDEX_CACHE_TTL`) | Search/browse | Metadata (title/description/installs) | No key; read-only | `skills_hub_skillssh.py:24-29` | VERIFIED |
| LobeHub index/agent | `https://chat-agents.lobehub.com/index.json` + `/{id}.json` | Local `SKILL.md` | Fetch | Agent JSON (title/desc/tags) | No key | `skills_hub_sources.py:276,329,333` | VERIFIED |
| GitHub tap/clone | `https://api.github.com/repos` + tarball | Local skills/plugins | Install/browse | Repo tarball + `skills.sh.json` | `GITHUB_TOKEN` optional (60/hr unauth) `skills_hub_github.py:73-75` | `skills_hub_github.py:28-32,38` | VERIFIED |
| Plugin catalog live JSON | `LIVE_CATALOG_URL` (docs site, `plugin_catalog.py:35`) | Local cache (6h TTL, 24h stale) | `load_catalog_live` | Catalog entries (name/repo/sha) | No key; failure → cache → in-tree | `plugin_catalog.py:35-41` | VERIFIED |
| OAuth device flow | xAI `XAI_OAUTH_DEVICE_CODE_URL`, OpenAI Codex, minimax, Qwen | Provider OAuth | Login `beam auth` | Device code, user code | User-initiated only | `auth_constants.py:94-105` | VERIFIED |
| Cron/delivery | `cron/jobs.py` + `scheduler.py` | Messaging platforms (Telegram/Discord/Slack) | Scheduled | Rendered message + attachments | Explicit `cronjob` tool / `beam cron` | `cron/AGENTS.md:8-15` | VERIFIED |
| Browser/CDP | `browser-harness` + CDP | Local browser via stdio/CDP | Browser tool | Tabs, screenshots, input | Ephemeral; `moss`/`lightpanda` modes | `pyproject.toml:134` | VERIFIED |
| Computer-use | `tools/computer_use/*`, `cua-driver` over MCP stdio (`[computer-use]` extra `pyproject.toml:410-413`) | Local desktop | Tool call | Screenshots, input events | Approval floors | `computer_use/cua_backend*` | PARTIALLY VERIFIED (targeting accuracy not live-tested) |
| Portal/billing | `portal.beam.ai` / `BEAM_PORTAL_BASE_URL` | — | Removed | — | — | `beam_billing.py` local stub (Batch 1); defaults `""` (`auth_constants.py:55-56`, `auth_beam.py:5-6`) | NOT IMPLEMENTED (network) |

**External retention** (provider stores, search indices, marketplace logs): **UNKNOWN** — provider privacy policies not verified in this stage.

## D. Local-storage inventory

| Category | Location mechanism | Protection | Retention / deletion | Copies |
|---|---|---|---|---|
| Sessions/history | `get_beam_home()/state.db` (SQLite, `beam_state*.py`); marker `state.db` (`beam_constants.py:304`) | Filesystem ACLs only (no encryption at rest in inspected ranges); `atomic_*` writers | Indefinite until user deletes profile; profile delete tombstone `profiles/.deleted` (`:302`) | `state.db-wal/shm` sidecars; `sessions/` logs (`agent_init.py:1178`) |
| `config.yaml` / `.env` | `get_beam_home()` (`beam_constants.py:210-219` `get_process_beam_home`, `get_beam_home` override-first) | Secrets in `.env` (`.env` read via `secret_scope.get_secret`); config `atomic_config_write` with fail-closed unreadable guard (`beam_cli/AGENTS.md`) | Indefinite until user edits/deletes | `~/.beam/config.yaml` + `profiles/*/config.yaml`; `.env` per profile |
| Auth tokens | `get_provider_auth_state("beam")` → local store; `resolve_beam_access_token` (removed Portal network) | OS filesystem; no DPAPI/secrets-vault in inspected ranges | Until logout/rotation | `auth.json` per home |
| Skills/plugins installed | `skills/` `.hub/lock.json` (`skills_hub.py:59-65`, `INDEX_CACHE_TTL=3600`) | Directory ACLs; quarantine scan first | Until uninstall; orphaned files possible (F-M2) | `.hub/index-cache/`, `quarantine/` |
| Cron | `cron/jobs.json` per home; tick lock `<home>/cron/.tick.lock` (`cron/AGENTS.md:29-31`) | Directory ACLs | Job records indefinite until `remove` | Ledger in `cron/executions*` |
| Logs | `get_beam_home()/logs/` (`agent_init.py:1178`), rotated on Windows (`concurrent-log-handler` `pyproject.toml:201`) | Plaintext (redaction via `redact_sensitive_text`) | Bounded by rotator; bulk delete removes primary but WAL/rotation archives may persist | `agent.log`, `gateway.log`, `audit.log` |

## E. External-service inventory

| Service | Role | Mandatory? | Data | Auth |
|---|---|---|---|---|
| `chatgpt.com/backend-api/codex` | Codex usage probe | Optional (only `provider=codex`) | Usage JSON + OAuth token | OAuth |
| `api.github.com` | Taps + app install tokens | Optional | Repo content; GitHub App JWT if configured | `GITHUB_TOKEN` optional |
| `clawhub.ai/api/v1` | Skills | Optional | Skill zips | None |
| `skills.sh` (+ Sitemap) | Discovery + GitHub fetch | Optional | Metadata | None |
| `chat-agents.lobehub.com` | Agents → `SKILL.md` | Optional | Agent JSON | None |
| Docs-site index | Beam skills/plugin JSON | Optional (cached fallback) | Catalog entries | None |
| Model providers (above) | Inference | **Mandatory for chat** | Prompt + history + tool results | User API key / OAuth |

No Beam-operated mandatory inference/billing host remains (defaults `""`).

## F. Privacy risks and gaps

- **High — No central egress disclosure (Prompt 12 G-P0-2).** Providers receive full history + tool output per turn; WebUI offers no per-data-class allowlist. Impact: PII/PHI in files/prompts leaves device whenever a tool reads it. **Mitigation proposed:** data-flow table + per-tool egress labels.
- **Medium — Log redaction coverage.** `terminal_tool.py:34-38` forces `redact_sensitive_text(..., force=True)` on terminal errors; provider error envelopes and marketplace audit log (`skills_hub.py:63`) not audited for credential leak in this stage. Requires log-sampling audit.
- **Low — Marketplace community trust.** ClawHub/LobeHub/community skills run with user shell via tool surface (`registry.register` at import, `tools/AGENTS.md:9-21`); guard + approval floors mitigate. No evidence of privilege escalation.
- **Low — Profile IPC.** `beamDesktop` bridge (`preload.ts:28`) + `fs-ipc.ts` resolver restrict renderer paths; `BEAM_HOME` override is `contextvars`-scoped (`beam_constants.py:28-34`), not `os.environ`. No cross-profile read demonstrated.
- **Unknown — Provider retention.** Cannot confirm deletion/retention at OpenAI/Anthropic/etc. from code alone.

## G. Transparency requirements (UI proposals only)

Disclose before fetch/install: destination host + data sent (query, zip hash, repo URL); before inference: provider + whether history/files/images are attached; before tool execution: file paths + external calls; for marketplace: source + trust level (`builtin|trusted|community` already stored `skills_hub_models.py:33`) + dependency list. No UI changes in this batch.

## H. Unverified areas

- Live provider payload contents (no network calls made) — NOT TESTED.
- Computer-use target accuracy / stale screenshots — NOT TESTED (needs real Desktop session).
- Windows DPAPI vault / Credential Manager integration — NOT TESTED.
- Deletion completeness (WAL sidecars, rotation archives, index caches) — PARTIALLY VERIFIED (code read, no deletion exercised).
- Browser/CDP remote billing proxies (`managed_modal`, `daytona`) — INFERRED (endpoints present in `tools/environments/*`, no live test).

*Evidence key: VERIFIED / PARTIALLY VERIFIED / INFERRED / NOT IMPLEMENTED / NOT TESTED / UNKNOWN per header.*
