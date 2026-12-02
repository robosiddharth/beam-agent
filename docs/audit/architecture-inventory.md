# Beam — Architecture and Dependency Inventory

> PROMPT 1 deliverable. Evidence-based only. Every conclusion cites file:line actually opened in this session. No application code modified.

## 1. Component Map

```
                          ┌──────────────────────────────┐
                          │  User Surfaces               │
                          │ CLI (cli.py / beam_cli/main.py)│ TUI (ui-tui/ via tui_gateway)
                          │ Dashboard (web/)               │ Desktop (apps/desktop/)
                          └───────┬──────────┬─────────────┘
                                  │          │
                                  ▼          ▼
        ┌─────────────────────────────────────────────────┐
        │ tui_gateway/ (JSON-RPC facade server.py)        │
        │  ├─ methods_*.py (config, session, bot_relay…)  │
        │  ├─ contracts/ (Pydantic Params/Result/Payload) │
        │  └─ transport: stdio / WebSocket via apps/shared│
        └───────┬──────────────────────────────┬──────────┘
                │                              │
                ▼                              ▼
       AIAgent (run_agent.py)          Gateway (gateway/run.py)
        ├─ agent/turn_*.py (loop)       ├─ gateway/run_*.py (phases)
        ├─ agent/conversation_loop      ├─ gateway/platforms/*.py
        ├─ providers/ (profiles)        ├─ gateway/session*.py
        └─ model_tools / toolsets       └─ cron/ (scheduler)
                │                              │
                ▼                              ▼
       tools/ (registry.py)            beam_state*.py (SessionDB)
        ├─ tools/environments/*        ├─ beam_constants.get_beam_home()
        ├─ tools/computer_use/*        └─ beam_yaml / beam_logging
        ├─ tools/browser_*             │
        └─ tools/mcp_*                 ▼
                │              ┌──────────────────┐
                ▼              │ pm/ (env manager) │
       skills/ (SKILL.md)      │ beam_platform/    │
       plugins/ (plugin.yaml)  │ native/fts5_cjk   │
       beam_capabilities/      └──────────────────┘
       (lazy facade over tools/skills/mcp)
```

**Layered facades (not yet owners):**

- `beam_engine/__init__.py:1-13` — “cognitive loop and execution orchestrator… legacy modules (`run_agent`, `agent/`) remain the implementation”
- `beam_services/__init__.py:1-12` — “headless local services… legacy modules (`beam_cli/`, `tui_gateway/`, `cron/`, `beam_state*.py`) remain the implementation”
- `beam_capabilities/__init__.py:1-12` — “legacy modules (`tools/`, `beam_cli/plugin_catalog.py`) remain the implementation”

All three use lazy `__getattr__` (`beam_engine/__init__.py:37-42`, `beam_services/__init__.py:37-42`, `beam_capabilities/__init__.py:35-40`) to keep imports cheap.

## 2. Component Inventory with Evidence

### CLI

- Entry: `beam_cli/main.py:1-9` (`beam`, `beam chat/gateway/setup/status/...`)
- REPL facade: `cli.py:1-7` (`BeamCLI` lives in `cli.py`, behaviour in `beam_cli/cli_*_mixin.py`)
- Subsystems (per `AGENTS.md:76-96`): `beam_cli/` (subcommands, setup, config, plugins loader, updater, `web_routers/`), `toolsets.py`, `model_tools.py`
- Config: three loaders (per `beam_cli/AGENTS.md` injected instructions): `load_cli_config()` (CLI), `load_config()` (`beam_cli/config.py`), `load_user_config_effective()` (gateway/TUI/cron). Verified loader names in `agent/agent_runtime_helpers.py:1635`, `2109`, `2242` (`from beam_cli.config import load_config`).
- Updater: transactional `plan → snapshot → apply → restart-per-kind → verify → report`; frozen compat `tests/compat/old_updater_surface.json:40+` lists `hermes_cli/*` paths.

### Backend Core

- Agent facade: `run_agent.py:1-7`; turn loop siblings `agent/turn_*.py` (`agent/AGENTS.md:21-46` lists 20+ phases: `turn_preflight`, `turn_request_assembly`, `turn_api_call`, `turn_tool_round`, `turn_context_compaction`, `turn_recovery`, `turn_finalizer`, `turn_summary`).
- `AIAgent.__init__` ~60 params (`agent/AGENTS.md:11-17`).
- State: `beam_state.py` facade + `beam_state_*.py` siblings; `beam_constants.py` profile-aware paths; `beam_yaml.py`, `beam_logging.py`.
- `mcp_serve.py:1-8` — stdio MCP server (`beam mcp serve`).
- `batch_runner.py:1-7` — parallel JSONL batch runner.
- `cli.py` + `run_agent.py` + `gateway/run.py` + `batch_runner.py` all repeat identical guarded bootstrap: `import beam_bootstrap` as “very first import — UTF-8 stdio on Windows” (`run_agent.py:9-14`, `beam_cli/main.py:11-19`, `batch_runner.py:9-15`, `gateway/run.py:6-11`).

### Frontend (web dashboard)

- `web/package.json:6-15` scripts: `dev: vite`, `build: node ../scripts/build/web.mjs`, `typecheck: tsc -b . --noEmit`, `test: vitest run`, `check: typecheck && test && lint`.
- Deps: `web/package.json:18-19` `@beam/shared` + legacy `@hermes/shared` both `file:../apps/shared`; `web/package.json:36-37` React `19.2.7`, `web/package.json:56` Vite `8.2.0`.
- PTY embedding: `web/` embeds real `beam --tui` via xterm.js; server `beam_cli/web_routers/*` + `beam_cli/web_server.py` (per `web/AGENTS.md` injected instructions).
- Legacy references: `web/vite.config.ts:24` comment cites `hermes_cli/web_server.py`, `web/vite.config.ts:112` `outDir: "../hermes_cli/web_dist"`.

### Desktop

- `apps/desktop/package.json:2` `beam-desktop`, `apps/desktop/package.json:9` `main: dist/electron-main.mjs`, `apps/desktop/package.json:13-60` scripts include `dev`, `build`, `dist`, `typecheck: tsc -p . --noEmit && tsc -p tsconfig.electron.json --noEmit && tsc -p tsconfig.e2e.json --noEmit`, `test:desktop`.
- Electron main: `apps/desktop/electron/main.ts:1-30` (ChildProcess, crypto, fs, http, tls, Electron `app, BrowserWindow, clipboard...`).
- React source: `apps/desktop/src/beam.ts`, `apps/desktop/src/beam.test.ts`; RPC via `apps/shared` (`JsonRpcGatewayClient`).

### Model Providers

- Declarative profiles: `providers/base.py:1-10` (`ProviderProfile` declares auth/endpoints/quirks; transport reads instead of 20+ flags).
- UA helper lazily imports CLI: `providers/base.py:35` `from beam_cli.version_info import get_version_info  # lazy: avoid layer cycle at import time`.
- Actual provider implementations live under `plugins/model-providers/` (per `AGENTS.md:87`) and `agent/` providers (`agent/AGENTS.md`, `pyproject.toml:229` `anthropic==0.87.0` extra, `pyproject.toml:423` `mistralai==2.4.8`, `pyproject.toml:432` `boto3`, etc.).
- Agent resolves providers via `beam_cli` heavily: `agent/agent_runtime_helpers.py:1766` `from beam_cli.providers import get_provider`, `2155` `determine_api_mode`, `2157` `from beam_cli.models import opencode_provider_family`.

### Authentication

- `beam_cli/auth.py`, `beam_cli/auth_codex.py`, `beam_cli/anon_auth.py` (upstream Nous free-tier sign-in), `beam_cli/beam_account.py` (portal).
- Evidence of coupling: `agent/account_usage.py:12` `from beam_cli.auth import AuthError...`, `agent/account_usage.py:151` `from beam_cli.beam_account import beam_portal_topup_url`, `agent/agent_runtime_helpers.py:1143` `from beam_cli.providers import is_actual_route`.

### Configuration

- `beam_cli/config.py` + `DEFAULT_CONFIG`, `_config_version` migration; `OPTIONAL_ENV_VARS` for secrets only; single writer seam `atomic_config_write` (per `beam_cli/AGENTS.md`).
- `.env` secrets-only rule; `config.yaml` behaviour (per `AGENTS.md:41` “no new `Beam_*` env vars for non-secret config”).
- `AGENTS.md:98-99` user state `~/.beam/config.yaml`, `.env`, `logs/` via `get_beam_home()`.

### Session Management

- `beam_state.py` facade + `beam_state_*.py` siblings; `agent/session_source.py`, `agent/session_persistence.py`.
- Profile isolation: `beam_constants.py` `get_beam_home()`; `beam_cli/profiles.py`; `gateway` multiplex per `gateway/AGENTS.md` profile-scope section.
- TUI sessions via `tui_gateway/server.py` facade + `methods_*.py`.

### Memory

- `agent/memory_provider.py` ABC (per `CONTRIBUTING.md:76`); in-tree providers `plugins/memory/` closed (`plugins/AGENTS.md:19-27`); external providers via `~/.beam/plugins/` or pip entry point, catalog `plugin-catalog/<name>.yaml`.
 widget: `run_agent.py` facade docs.

### Plugins / Skills

- Plugins: `plugins/AGENTS.md:9-15` “Plugins never touch core… MUST NOT modify `run_agent.py`, `cli.py`, `gateway/run.py`”; loader `plugins/plugin_loader.py`, storage `plugins/plugin_storage.py`, utils `plugins/plugin_utils.py`.
- Skills: `skills/` built-in, `optional-skills/` shipped not active, `agent/skill_commands.py` injects as user message not system prompt (per `beam_cli/AGENTS.md`).
- Catalog: `plugin-catalog/README.md` admission rules; `CONTRIBUTING.md:107` pins catalog entries to exact commit.
- `beam_capabilities` lazy facade aggregates `tools`, `skills`, `mcp`, `marketplace` (`beam_capabilities/__init__.py:18-23`).

### MCP

- Server: `mcp_serve.py:26-35` (`from mcp.server import MCPServer`, `mcp 2.0 removed mcp.server.fastmcp`).
- Client: `tools/mcp_*.py`, `tools/computer_use/*` uses MCP stdio to `cua-driver` (per `pyproject.toml:410-413` `computer-use` extra).
- Backend dep: `pyproject.toml:394-398` `mcp==2.0.0`, `httpx2==2.7.0`, `starlette==1.3.1`.

### Tool Execution

- Registry: `tools/AGENTS.md:9-21` — `tools/registry.py` no deps, each tool calls `registry.register()` at import; `model_tools.py` `discover_builtin_tools()`; `run_agent/cli/batch_runner/environments` consume.
- Toolsets: `toolsets.py` `_BEAM_CORE_TOOLS` default bundle; `model_tools.py` `handle_function_call()`.
- `tools/environments/*`: `base.py`, `local.py`, `docker.py`, `ssh.py`, `modal.py`, `daytona.py`, `vercel_sandbox.py`, `singularity.py`, `remote_common.py`, etc.
- Middleware/hooks: `agent/agent_runtime_helpers.py:2534` `from beam_cli.plugins import _dispatch_pre_tool_call_hooks`, `2565` `from beam_cli.middleware import apply_tool_request_middleware`, `2624` `run_tool_execution_middleware`.

### Browser Automation

- `tools/browser_tool_cloud.py`, `tools/browser_tool_session.py`, `tools/browser_use_cli.py`, `tools/browser_tool_lightpanda_fallback.py` (seen in `git status` modified list).
- Core dep `browser-harness==0.1.13` per `pyproject.toml:134`; `websockets==15.0.1` per `pyproject.toml:129`.
- Env backends include `managed_modal.py`, `modal.py`, `daytona.py`.

### Computer-Use Automation

- `tools/computer_use/backend.py`, `cua_backend.py`, `cua_backend_capture.py`, `cua_backend_driver.py`, `cua_backend_input.py`, `cua_backend_parse.py` (modified list).
- Desktop Bot Desktop: `tools/bot_desktop/sandbox_host.py`; `tools/bot_desktop/runtime.py` (per `pyproject.toml:675-677` package-data).
- Virtual mouse: `agent/virtual_mouse.py`, `tools/computer_use/virtual_mouse.py` (untracked files in `git status`).

### Storage

- Local filesystem under `BEAM_HOME`: `beam_constants.py` `get_beam_home()`, `beam_state_dbfile.py`, `beam_state_fts.py`, SQLite WAL, `native/fts5_cjk/fts5_cjk.c` + vendor `sqlite3.h` (FTS5 CJK extension, `native/fts5_cjk/build.sh`).
- Archive/attachments: `tools/file_operations.py`, `tools/file_tools.py`, `tools/environments/file_sync.py`.
- `setup.py:4-8` warns wheel would ship without `locales, skills, optional-mcps, web_dist, tui_dist, plugin manifests`.

### Background Tasks

- Cron: `cron/jobs.py` + `cron/scheduler.py` (`cron/AGENTS.md:8-15`); ticker binds profile scope sequentially (`cron/AGENTS.md:31-36`); inactivity watchdog 600s (`cron/AGENTS.md:18-22`).
- Gateway background notifications: `gateway/run_notifications.py` (per `gateway/AGENTS.md` “`arm_process_watcher`”).
- Process registry: `tools/process_registry.py` (inferred from `tests/tools/test_process_registry.py` modified list).

### Networking

- HTTP: `httpx[socks]==0.28.1` (`pyproject.toml:51`), `requests==2.33.0` (`pyproject.toml:57`), `truststore==0.10.4` (`pyproject.toml:48`), `agent/ssl_verify.py`.
- Web: `fastapi>=0.104.0,<1` + `uvicorn>=0.31.0,<1` (`pyproject.toml:137-143`), `python-multipart` (`pyproject.toml:150`).
- Messaging: `python-telegram-bot[webhooks]==22.8`, `discord.py[voice]==2.7.1`, `slack-bolt==1.30.0` etc. (`pyproject.toml:263-270`).

### Application Updates and Packaging

- `setup.py:4-25` blocks wheel/sdist outside Nix (`BEAM_NIX_BUILD`); editable installs only.
- `pyproject.toml:547-553` `setuptools.build_meta` with `setuptools==83.0.0`, `wheel`.
- `pyproject.toml:613-677` `packages.find.include` lists `agent, tools, beam_cli, beam_engine, beam_services, beam_capabilities, gateway, tui_gateway, cron, acp_adapter, plugins, providers, beam_platform, pm`; `package-data` ships locales/skills/plugin manifests/`pm/lock.json`.
- `pyproject.toml:575-611` `[tool.uv]` `default-groups = []`, `environments = ["python_version >= '3.14'"]`, `exclude-newer = "3 days"`.
- npm workspaces: `package.json:6-10`; desktop `apps/desktop/package.json:26-39` `build`, `dist`, `dist:win`, `dist:linux`, `builder` via electron-builder.
- `pm/AGENTS.md:14-18` PM owns env changes (`pm.sync_venv`, `pm.build_environment`); “Do not mutate Beam environments with raw pip or uv.”
- `.github/workflows/` 50 files (verified via shell) including `lockfile-diff.yml`, `uv-lockfile-check.yml`, `supply-chain-audit.yml`, `osv-scanner.yml`.

## 3. Dependency Map (import-level, evidence-based)

**Top-level import direction (verified via grep/reads):**

```
cli.py ──► beam_cli.cli_*_mixin (beam_cli/main.py docs)
run_agent.py ──► agent/* (run_agent.py:39-40 session_source, beam_constants)
agent/* ──► beam_cli/* (heavily: agent/account_usage.py:12-14, agent/agent_runtime_helpers.py:18,1143,1406,...)
providers/base.py ──► beam_cli.version_info (lazy, providers/base.py:35-38)
tools/* ──► tools/registry.py (tools/AGENTS.md:9-12)
tools/* ──► agent.secret_scope (tools/AGENTS.md:31)
gateway/* ──► beam_cli/gateway.py, beam_constants, beam_state (gateway/AGENTS.md, gateway/run.py:1-4)
tui_gateway/* ──► agent/* + beam_state + tools (tui_gateway/AGENTS.md:12)
cron/* ──► beam_state + beam_constants + agent (cron/AGENTS.md:29-31)
beam_engine ──► (lazy) run_agent/agent (beam_engine/__init__.py:11-12)
beam_services ──► (lazy) beam_cli/tui_gateway/cron/beam_state (beam_services/__init__.py:10-11)
beam_capabilities ──► (lazy) tools/beam_cli/plugin_catalog (beam_capabilities/__init__.py:9-10)
pm/* ──► beam_cli/runtime_provider, beam_platform (pm/AGENTS.md, pyproject.toml:394+)
web/src ──► @beam/shared + @hermes/shared (web/package.json:18-19)
apps/desktop/src ──► apps/shared (desktop AGENTS)
```

**Frontend → backend:**
- `tui_gateway/AGENTS.md:4-5` “`tui_gateway` is ALSO the backend the Desktop app and the dashboard `/chat` talk to — changes here have three consumers.”
- Wire generated from Python contracts: `tui_gateway/contracts/` → `apps/shared/src/gateway-contract.generated.ts` (`tui_gateway/AGENTS.md:36-44`).

## 4. Architectural Weaknesses

### 4.1 Circular / Layered Ambiguity

- **Agent → CLI coupling**: `agent/*` imports `beam_cli/*` in dozens of places (`agent/account_usage.py:12-13`, `agent/agent_runtime_helpers.py:18,1406,1440,1635,...`). CLI already owns `cli.py` facade; agent depending on CLI inverts layering. Mitigated only by scattered lazy imports, not by ownership.
- **Provider layer cycle**: `providers/base.py:35` comment “lazy: avoid layer cycle at import time” importing `beam_cli.version_info` — proof of existing cycle pressure.
- **Facade ownership gap**: `beam_engine`, `beam_services`, `beam_capabilities` are pure lazy re-export shims (`beam_engine/__init__.py:19-23`, `beam_services/__init__.py:18-23`, `beam_capabilities/__init__.py:17-21`). Implementation stays in legacy modules, so dependency direction is ambiguous: new code could target either facade or legacy, both “stable” per docstrings (`beam_engine/__init__.py:11-12`).

### 4.2 Excessive Coupling

- **Config loaders**: three loaders with different merge/overlay semantics (`load_cli_config` vs `load_config` vs `load_user_config_effective`). Gateway reads YAML raw, not through `DEFAULT_CONFIG` (per `gateway/AGENTS.md` “The gateway reads user YAML **raw**”). `agent/agent_runtime_helpers.py` calls `load_config`, `load_config_readonly`, `load_config` variants in same file (`1635`, `1726`, `2109`, `2242`).
- **Triple consumer backend**: `tui_gateway` must satisfy Ink TUI (stdio), Desktop (WebSocket via `apps/shared`), and dashboard `/chat` (PTY + WS). Change surface is 3x per `tui_gateway/AGENTS.md:4-5, 32-33`.
- **Gateway adapters ↔ profile scope**: `gateway/AGENTS.md` Profile scope mandates `_profile_runtime_scope`, `_standalone_launch_scope`, secret-scope reads via `get_scoped_secret` / `platform_gate_env`; any new standalone path must gate on helper, not config flag (#112878). High coupling of `gateway`, `agent/secret_scope.py`, `beam_constants`, `beam_cli/env_loader.py`.

### 4.3 Duplicate Implementations

- **Config loading**: three loader paths (above).
- **Process-spawn**: `gateway/run.py`, `gateway/run_shutdown.py`, `gateway/slash_commands.py` each carry `ASYNC220` baseline ignores (`pyproject.toml:765-767` “Legacy blocking spawn sites… pending their own fixes”). `beam_cli/web_routers/profiles.py` (`pyproject.toml:769`) also duplicated blocking pattern.
- **Windows shadow**: `pywinpty`, `pywin32`, `winrt-*`, `concurrent-log-handler` conditional deps (`pyproject.toml:151-201`) duplicate POSIX paths; `ptyprocess` vs `pywinpty` split (`pyproject.toml:375-378`).

### 4.4 Legacy Namespaces (Hermes/Nous remnants)

- `web/vite.config.ts:24,112` — `hermes_cli/web_server.py`, `../hermes_cli/web_dist`
- `web/src/themes/presets.ts:12`, `web/src/themes/fonts.ts:19`, `web/src/themes/context.tsx:184` — `hermes_cli/web_server.py`
- `web/src/pages/ProfilesPage.tsx:50`, `ModelsPage.tsx:1157`, `EnvPage.tsx:493`, `ChatPage.tsx:14` — `hermes_cli/profiles.py`, `hermes_cli/config.py`, `hermes_cli/web_server.py`
- `web/src/lib/gatewayClient.ts:18` imports `buildHermesWebSocketUrl` from `@hermes/shared` — **typecheck failure** (see §6) because shared exports `buildBeamWebSocketUrl`.
- `web/package.json:19` still depends on `@hermes/shared`.
- `tests/compat/old_updater_surface.json:40+` freezes `hermes_cli/*` filenames as updater contract — renaming is gated by old-updater takeover (`tests/compat/README.md:48`).
- `plugins/AGENTS.md:10` cites `hermes_cli/main.py` as a file plugins must not touch; `CONTRIBUTING.md:27-30` still links `NousResearch/Beam-agent`.
- `setup.py:34` duplicate `os.environ.get("BEAM_NIX_BUILD") == "1" or os.environ.get("BEAM_NIX_BUILD") == "1"` — copy/paste artifact.

### 4.5 Fragile Initialization

- Bootstrapping requires `import beam_bootstrap` as first import (4 copies, see §2 Backend Core). Missing registration after interrupted `beam update` breaks all four entry points similarly.
- `beam_cli/_early_recovery.restore_interrupted_pull()` must run before any other `beam_cli` import (`run_agent.py:20-24`, `beam_cli/main.py:26-29`). If it is skipped, a half-written tree fails at next import.
- Python version split: `.venv` 3.12.10 vs `pyproject.toml` 3.14-only markers; PM must supply 3.14 (`CONTRIBUTING.md:120`). Runtime on 3.12 is NOT VERIFIED.

### 4.6 Components That Cannot Fail Independently

- **Agent turn loop is synchronous** (`agent/AGENTS.md:23` “Entirely synchronous”). A hung `client.chat.completions.create` blocks tools, gateway, and TUI until interrupt/budget fires.
- **TUI gateway is sole backend for 3 clients** (`tui_gateway/AGENTS.md:4-5`). A `tui_gateway` crash kills TUI, Desktop, and dashboard chat simultaneously.
- **Cron ticker multiplexes N profiles sequentially** (`cron/AGENTS.md:31-36`). A slow profile tick delays all later profiles in same tick (single ticker, not N threads, by design to avoid module-global races).
- **PM owns all env mutation** (`pm/AGENTS.md:14-16`). A `pm` lock/sync failure blocks `beam pm lock`, `scripts/run_tests.sh` (which rebuilds env), and any `ensure_environment` lazy install.

### 4.7 Dead Code / Unused Dependencies (NOT VERIFIED)

- `pyproject.toml:218-524` declares dozens of extras (`anthropic`, `exa`, `firecrawl`, `fal`, `edge-tts`, `neutts`, `kittentts`, `piper`, `modal`, `daytona`, ...). `[all]` policy (`pyproject.toml:494-524`) explicitly excludes most, but full usage requires `rg` per extra — not run in this stage. Labelled **NOT VERIFIED** for unused status.
- `setup.py` wheel guard (`setup.py:36-45` `_BLOCK_MESSAGE`) — dead path for non-Nix users by design, but still referenced in docs.
- `beam_engine` / `beam_services` / `beam_capabilities` facades: if legacy imports remain canonical, facades are dead unless migration completes. Import counts not measured — **NOT VERIFIED**.

### 4.8 Hidden Infrastructure Dependencies

- `nemo-relay>=0.10,<0.11` native wheel with 5-platform matrix (`pyproject.toml:216`) — unavailable platforms get hard failure, not fallback (comment cites Termux #76469).
- `truststore`, `certifi`, OS trust (`pyproject.toml:41-48`), `tzdata` Windows-only (`pyproject.toml:116`), `psutil` git SHA for Android (`pyproject.toml:126`).
- `browser-harness` (`pyproject.toml:134`) rides core deps so Desktop bundle ships without separate tool env.
- `native/fts5_cjk` SQLite extension requires `build.sh` toolchain (NOT VERIFIED on Windows).

## 5. Components Requiring Further Investigation

1. **Config loader convergence** — which loader (`load_cli_config` vs `load_config` vs `load_user_config_effective`) is authoritative per surface; `rg -n "load_(cli_config|config|user_config_effective)"` across `beam_cli/`, `gateway/`, `agent/`, `cron/`.
2. **Agent → beam_cli inversion** — whether `agent/` should own provider/auth/config interfaces instead of importing `beam_cli/`; measure import counts and propose ABC seam.
3. **Cron sequential ticker scaling** — `cron/scheduler.py`, `cron/scheduler_provider.py::_start_multiplex`, `scheduler_thread.py::SupervisedTickerThread` isolation guarantees.
4. **Gateway streaming contract** — `gateway/platforms/*` draft-stream invariant (per `gateway/AGENTS.md` stream contract) test coverage `tests/gateway/test_stream_final_contract.py`.
5. **Desktop ↔ serve backend coupling** — `apps/desktop/electron/main.ts`, `apps/shared` client, `beam_cli/web_routers/gateway*.py`, `_spawn_beam_action` lifecycle (gateway survives app by design per `gateway/AGENTS.md`).
6. **PM env rebuild cost** — `pm.build_environment`, `scripts/run-in-beam-env`, `scripts/_activation.sh` — test runner rebuild time on Windows.
7. **Memory provider ABC** — `agent/memory_provider.py`, `plugins/memory/`, `agent/curator*.py` (future removal of byterover/retaindb Oct 2026 per `plugins/AGENTS.md:19-27`).
8. **Browser/computer-use permissions** — `tools/browser_*.py`, `tools/computer_use/cua_backend*.py`, `tools/environments/local.py` approval/sandbox interaction; verify on Windows (no CI lane seen for computer-use headful).
9. **Updater fleet scope** — `beam_cli/update_cmd*.py`, `update_fleet_scope.py`, `update_handoff.py` frozen surface (`tests/compat/old_updater_surface.json`).
10. **Otel/metrics** — `pyproject.toml:428-431` `otlp` extra (opentelemetry-sdk) lazy via PM; shared-metrics consent surface `tui_gateway/methods_shared_metrics.py`.

## 6. Baseline Verification (from PROMPT 0, re-confirmed)

- HEAD `435d268a`, branch `main`, 6440 status entries, 6324 files changed vs HEAD.
- `tests/test_beam_constants.py`: 3 failed / 43 passed / 6 skipped.
- `web` typecheck: `gatewayClient.ts:18` `buildHermesWebSocketUrl` TS2724.
- Desktop typecheck / vitest: timeout, NOT VERIFIED.
