# PROMPT 17 — Remote Tool and MCP Data Disclosure

## 1. Actual integration inventory (verified paths)

**Registry/dispatch:** `model_tools.py:1-7` thin layer over `tools/registry.py`; `handle_function_call` at `model_tools.py:873` is the single dispatch entry for every tool call (bridge unwrapping, middleware, `_pre_dispatch_guards` at `:766-801`, `_execute_tool` at `:823+`).

| Integration | Path | Classification |
|---|---|---|
| `web_search` tool | `tools/web_tools.py:302` `web_search_tool` → `agent.web_search_registry.get_active_search_provider` | REMOTE (`tools/tool_privacy.py` exact map) |
| `web_extract` | `tools/web_tools_extract.py:118` `get_active_extract_provider` | REMOTE (target URL host) |
| Terminal `terminal` | `tools/terminal_tool.py:1-19` backends `local/docker/ssh/modal/daytona/vercel` | LOCAL if `TERMINAL_ENV=local`; MIXED otherwise (SSH/cloud) — runtime `os.getenv` check |
| Browser `browser_*` | `tools/browser_*`, `browser-harness==0.1.13` (`pyproject.toml:134`) | MIXED (CDP local + navigation to remote sites) |
| Computer-use `computer_use_*` | `tools/computer_use/*` via `cua-driver` over MCP stdio (`[computer-use]` extra `pyproject.toml:410-413`) | MIXED (local screenshots + external browser actions) |
| MCP tools `mcp_*` | `tools/mcp_tool.py:3` (config `stdio` / Streamable HTTP / SSE at `:157-167`) | LOCAL (stdio) / REMOTE (HTTP/SSE) / UNKNOWN (no transport) |
| Marketplace `skills_search`/`skills_install` | `skills_hub_search.py:17-22`, `skills_hub_install.py:60-80` | MIXED (local copy + registry fetch on install only) |
| Skills/plugins (shell scripts) | `registry.register()` at import (`tools/registry.py:1-7`) | UNKNOWN unless declared (runs as user shell) |
| Local tools (`read_file`, `write_file`, `todo`, `memory`, `skill_view`) | Registry handlers + `approval_floors.py:1-7` | LOCAL (no additional egress beyond provider call, separately disclosed) |

No network behavior inferred from names — MCP/browser/terminal distinctions from `TERMINAL_ENV` and config `transport`.

## 2. Classification rules

`tools/tool_privacy.py` (`LOCAL|REMOTE|MIXED|USER-INITIATED EXTERNAL ACTION|UNKNOWN`):
- LOCAL: exact local set + terminal `TERMINAL_ENV=local` + MCP stdio.
- REMOTE: `web_search`/`web_extract`/`search_*` + MCP http/sse.
- MIXED: browser/computer-use/cron + terminal non-local + marketplace.
- USER-INITIATED: `open_external` (`shell.openExternal` equivalent).
- UNKNOWN: all other tools (including `mcp_*` without transport) → destination is the fallback phrase, never “local”.

## 3. Disclosure design / UI

- **Runtime classification:** `classify_tool(name, args, transport)` — pure, no network.
- **Enforcement boundary:** `model_tools.handle_function_call` inserts a gate after `_pre_dispatch_guards` (existing plugin/edit approvals preserved untouched at `:937-944`) and before `_execute_tool`. Remote/mixed without acknowledgement → blocked `tool_error` naming the integration, classification, destination, and Settings path. Disclosure-store failure → fail-closed for non-LOCAL, fall-through for LOCAL.
- **Provider acknowledgement separation:** tool gate never reads `privacy-acknowledgement.ts` map; different key (`integration|destination|v1` in file) — provider ack cannot satisfy tool gate.

## 4. Acknowledgement storage

`tools/tool_disclosure.py` — `~/.beam/.privacy/privacy-acks.json` `{key: {version, classification}}`. Keys: `tool_name|destination|v1` lowercased. Stores no content/credentials. Settings read-only renders map keys; never writes.

## 5. Settings integration

`app/settings/privacy-settings-section.tsx` renders classification table (8 rows + UNKNOWN note) inside the existing Safety → Privacy subpage alongside `SharedMetricsSettings` (`config-settings.tsx`). Read-only (`acknowledged` from stored provider map; tool acks listed by key count only).

## 6. Tests (exact results)

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_tool_disclosure_p17.py tests/test_cache_isolation_p13.py
# 17 passed in 2.32s (10 tool + 7 cache)

& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_remediation_batch_9.py
# 2 passed in 7.80s (earlier combined run: TimeoutExpired flake, isolated re-run green)

cd apps/desktop
npx vitest run src/store/privacy-acknowledgement.test.ts src/components/privacy-destination.test.ts src/app/settings/privacy-settings-section.test.tsx
# 3 files, 12 tests passed (Prompt 16 set)

npx eslint src/app/settings/privacy-settings-section.tsx
# exit 0
```

Enforcement sanity (executed): `handle_function_call('web_search')` → blocked privacy-ack required; `handle_function_call('read_file')` → content returned. Marketplace code untouched; billing/banking tests unchanged.

**NOT RUN:** full `tsc -p . --noEmit` (V8 OOM exit 134 — pre-existing R4, not claimed).

## 7. Architectural blockers / unknowns

- UNKNOWN tools get fallback text but are **not gated** (only REMOTE/MIXED are) — a custom skill that exfiltrates would not be blocked. Gating UNKNOWN would break local custom tools; needs per-tool manifest.
- Browser/computer-use destination is generic (“websites you select”), not per-URL — material scope change not detected. Acceptable for first-use; per-URL requires prompt/UX design.
- Settings table is static for tool categories; enabled/disabled state reflects no backend probe (catalog presence ≠ enabled — noted in UI copy).

## Classification

**PARTIALLY FIXED** — remote/mixed first-use gate + storage + settings list verified; UNKNOWN gating, per-URL scope, and enabled-state probing remain.
