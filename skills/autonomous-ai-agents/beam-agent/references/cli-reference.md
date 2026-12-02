# Beam CLI Reference

Live sources when anything looks stale: `beam --help`, `beam <command> --help`,
reference/cli-commands

### Global Flags

```
beam [flags] [command]        (no subcommand = interactive chat)

  --version, -V             Show version
  -z, --oneshot PROMPT      One-shot: print ONLY the final response (for scripts/pipes)
  -m MODEL  --provider P    Model/provider override for this invocation
  -t, --toolsets LIST       Comma-separated toolsets for this invocation
  --resume, -r SESSION      Resume session by ID or title
  --continue, -c [NAME]     Resume by name, or most recent session
  --worktree, -w            Isolated git worktree mode (parallel agents)
  --skills, -s SKILL        Preload skills (comma-separate or repeat)
  --profile, -p NAME        Use a named profile
  --yolo                    Skip dangerous command approval
  --tui / --cli             Force the Ink TUI / classic REPL
  --ignore-rules            Skip AGENTS.md/SOUL.md/memory/skill injection
  --safe-mode               Disable ALL customizations (troubleshooting)
  --pass-session-id         Include session ID in system prompt
```

### Chat

```
beam chat [flags]
  -q, --query TEXT          Single query, non-interactive
  --image PATH              Attach a local image to a single query
  -Q, --quiet               Suppress banner, spinner, tool previews
  --checkpoints             Enable filesystem checkpoints (/rollback)
  --max-turns N             Cap tool-calling iterations
  --source TAG              Session source tag (default: cli)
```
(plus the global flags above)

### Configuration

```
beam setup [section]      Wizard (model|tts|terminal|gateway|tools|agent)
beam model                Interactive model/provider picker
beam fallback [add|remove|list]  Fallback provider chain
beam config [show|edit|get|set|unset|path|env-path|check|migrate]
beam login / logout       OAuth sign-in / clear stored auth
beam doctor [--fix]       Check dependencies and config
beam status [--full]      Component summary (--full: every section)
```

### Tools & Skills

```
beam tools [list|enable NAME|disable NAME]   Per-platform toolsets (curses UI with no args)

beam skills list|browse|search QUERY|inspect ID
beam skills install ID    Hub identifier OR a direct https://…/SKILL.md URL
beam skills config        Enable/disable skills per platform
beam skills check|update|uninstall|publish PATH
beam skills tap add REPO  Add a GitHub repo as a skill source
beam bundles              Skill bundles (one /<name> alias loads several skills)
```

### MCP Servers

```
beam mcp add NAME (--url or --command) | remove | list | test NAME
beam mcp catalog | install NAME     Curated catalog install
beam mcp configure NAME             Toggle tool selection
beam mcp serve                      Run Beam as an MCP server
```
Details (transport, tool discovery, catalog): `references/native-mcp.md`.

### Gateway (Messaging Platforms)

```
beam gateway run|install|start|stop|restart|status|setup
```

20+ platforms: Telegram, Discord, Slack, WhatsApp (Baileys + Business Cloud API), iMessage (Photon — `beam photon setup`), Signal, Email, SMS, Matrix, Mattermost, Teams, LINE, SimpleX, ntfy, Google Chat, Home Assistant, DingTalk, Feishu, WeCom, Weixin, API Server, Webhooks. Open WebUI connects via the API Server adapter. Most adapters ship under `plugins/platforms/`.
Docs: user-guide/messaging/

### Sessions

```
beam sessions list|browse|rename ID TITLE|delete ID|export OUT|prune|stats
```

### Cron / Webhooks

```
beam cron list|create SCHED|edit ID|pause|resume|run ID|remove|status
    Schedules: '30m', 'every 2h', '0 9 * * *', ISO timestamp
beam webhook subscribe NAME|list|remove NAME|test NAME
```
Webhook payloads/routes: `references/webhooks.md`.

### Profiles

```
beam profile list|create NAME (--clone|--clone-all|--clone-from)|use|show|delete
beam profile rename A B | alias NAME | export NAME | import FILE
beam profile migrate-identity A B   Retry a completed rename's session/routing identity migration
```

### Credentials & Pools

```
beam auth                 Interactive credential manager
beam auth add [PROVIDER]  Add OAuth or API-key credential (beam, openai-codex, qwen-oauth, …)
beam auth list|remove P IDX|reset PROVIDER|status
```
Multiple credentials per provider form a pool that rotates automatically and skips exhausted keys.

### Other

```
beam desktop / gui        Native desktop app
beam dashboard            Web admin panel + embedded chat (--stop / --status)
beam proxy                OpenAI-compatible local proxy backed by an OAuth provider
beam portal               Quick setup / sign in via Beam Portal
beam kanban <verb>        Multi-agent work-queue board
beam project              Named multi-folder workspaces
beam skin list|use|set    Switch/tweak skins (see references/themes.md)
beam pets <verb>          Pet mascots (see references/petdex.md)
beam memory setup|status|off|reset   Memory provider
beam secrets bitwarden|onepassword   External secret stores
beam moa                  Mixture-of-Agents slots
beam hooks / security / backup / import / checkpoints / console
beam logs [-f] [errors]   View agent/error logs
beam send                 One-off message through a gateway platform
beam pairing / plugins / insights / journey / computer-use
beam acp                  ACP server (IDE integration)
beam completion bash|zsh|fish
beam update / uninstall / claw migrate
```

Plugin- and provider-supplied subcommands (e.g. `beam photon setup`) only appear once their plugin is installed/active.

### Where to Find Things

| Looking for... | Location |
|---|---|
| Config options | `beam config edit` · [Configuration docs](user-guide/configuration) |
| Tools / toolsets | `beam tools list` · [Tools reference](reference/tools-reference) |
| Skills catalog | `beam skills browse` · [Skills catalog](reference/skills-catalog) |
| Provider setup | `beam model` · [Providers guide](integrations/providers) |
| Env variables | `beam config env-path` · [Env vars reference](reference/environment-variables) |
| Gateway logs | `~/.beam/logs/gateway.log` (or `beam logs`) |
| Sessions | `beam sessions browse` (reads state.db) |
