# Vision Model — Beam AI Agent (`2026-11-30T1316Z_9cffe64`)

**Vision Status:** `EVIDENCED` *(confirmed at Vision Checkpoint 2026-11-30)*

## Core Vision Statement
The product should enable individual developers, operators, and power users in local-first and multi-host desktop/CLI environments to run an autonomous AI assistant that executes tools, learns skills and memory across sessions, coordinates multi-bot rooms and background jobs, and integrates with external providers/MCP servers through a unified Electron desktop UI, web/RPC gateway, and CLI — under strict per-profile isolation (`BEAM_HOME`), prompt-cache preservation, and local-first sovereignty (no mandatory cloud account or proprietary billing).

## Evidenced Sources
- `SRC-001` (`README.md`, Product overview): "Beam AI is an autonomous, sovereign AI agent with full tool-calling, persistence, and continuous skill execution capabilities."
- `SRC-002` (`AGENTS.md#What Beam Is`): "Beam is a personal AI agent that runs the same agent core across a CLI, a messaging gateway (Telegram, Discord, Slack, ~20 platforms), a TUI, and an Electron desktop app. It learns across sessions (memory + skills), delegates to subagents, runs scheduled jobs, and drives a real terminal and browser. It is extended primarily through **plugins and skills**, not by growing the core."
- `SRC-003` (`AGENTS.md#What Beam Is` invariants): "Per-conversation prompt caching is sacred." & "The core is a narrow waist; capability lives at the edges."
- `SRC-004` (`apps/desktop/package.json`): `"name": "beam-desktop"`, `"description": "Native desktop application for Beam AI Agent."`

## Core Objectives
- `OBJ-001` (`SRC-001`, `SRC-002`, `SRC-004`): Provide a cohesive, responsive Electron Desktop + local FastAPI/WebSocket backend experience covering chat, model/provider configuration, skills/plugins marketplace, cron scheduling, kanban, and multi-bot group rooms.
- `OBJ-002` (`SRC-001`, `SRC-002`): Preserve per-profile isolation under `BEAM_HOME`, durable session/cron/room persistence, and local backup/restore without requiring cloud billing or proprietary portal sign-in.
- `OBJ-003` (`SRC-002`, `SRC-003`): Support safe extensible capability execution (tools, MCP servers, subagent delegation, plugins, browser/computer use, voice/TTS, SSH remote profiles) with fail-closed validation and bounded resource usage.

## Key Invariants
- `INV-001` (`SRC-003`): Per-conversation prompt caching is preserved; system-prompt/skill changes defer to the next session unless explicitly requested.
- `INV-002` (`SRC-001`, `SRC-002`): Profiles are isolated under `BEAM_HOME` and local-first operation works without proprietary cloud login or billing.
- `INV-003` (`SRC-002`): Extensions arrive via skills, MCP servers, and plugins (`PluginContext`) rather than growing core tool surface unnecessarily.

## Confirmed Vision Checkpoint Decisions (2026-11-30)
1. **Target Operation Scope (`SRC-005`):** Local-first Desktop + optional SSH remote gateways only; standalone multi-user web deployment is outside mandatory release scope.
2. **Existing Errors (`SRC-006`):** Pre-existing ESLint formatting/import-order warnings tracked as non-blocking cleanup; investigate the 4 failing tests in `tests/tui_gateway/` and fix genuine failures.
3. **Marketplace Origin (`SRC-007`):** Keep `https://hermes-agent.nousresearch.com` strictly for Skills/Plugins Marketplace discovery/browsing, isolated and configurable; no auth, billing, cloud profiles, core startup, or telemetry usage.
4. **Working Copy Dependencies (`SRC-008`):** Approved `uv sync --locked` and `npm ci` sequentially inside `E:\beam-audit-copy`.
