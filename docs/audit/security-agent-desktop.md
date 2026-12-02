# Beam — Security Audit: AI Agents, Electron, Execution

> PROMPT 3 deliverable. Evidence only, exact `file:line`. No code changes. No secret values.

## Scope

**A. Agent execution** — `tools/approval_floors.py:1-80`, `tools/terminal_tool.py:1-80`, `tools/file_tools_paths.py:1-80`, `tools/tts_command_provider.py:1-130,330-370`, `agent/AGENTS.md` (secret scope, memory, delegation)
**B. Prompt injection** — `tools/threat_patterns.py:1-50`, `agent/AGENTS.md` (prompt-caching invariant, prompt builder), `agent/skill_commands.py` via behavior note, `model_tools.py`/`tools/registry.py` via `tools/AGENTS.md:9-21`
**C. Electron** — `apps/desktop/electron/session-windows.ts:49-60`, `apps/desktop/electron/preload.ts:1-150`, `apps/desktop/electron/fs-ipc.ts:1-247`, `apps/desktop/electron/external-open.ts:1-139`, `apps/desktop/electron/window-open-policy.ts:1-106`, `apps/desktop/electron/challenge-window.ts:1-179`, `apps/desktop/electron/main.ts:791-792,13697-13698,15059-15091`
**Scanners run:** none. **Tools available and used:** `read`/`grep`/`glob` only.

## Critical

*None confirmed.* No path was traced from untrusted model/tool content to arbitrary main-process or OS code execution without an explicit user approval or operator-armed config.

## High

*None confirmed.* See Medium for the highest-risk verified surfaces.

## Medium / Low

### M1. Electron chat windows enable `webviewTag: true` + `devTools: true` (Medium, confirmed broadening)

**Location:** `apps/desktop/electron/session-windows.ts:49-60`

```ts
function chatWindowWebPreferences(preloadPath: string) {
  return {
    preload: preloadPath,
    contextIsolation: true,
    webviewTag: true,
    sandbox: true,
    nodeIntegration: false,
    devTools: true,
    autoplayPolicy: 'no-user-gesture-required' as const,
    focusOnNavigation: false
  }
}
```

Used for main + secondary + HUD windows (`apps/desktop/electron/main.ts:15090`, `13780`, `13879`).

**Path:** prompt-injected or XSS content in the renderer (e.g., pasted web HTML via artifact preview) → renderer JS creates `<webview>` (`webviewTag: true` allows it) → guest content runs under Chromium with the preview partition. Mitigating code exists: `apps/desktop/electron/main.ts:13697-13698` `will-attach-webview` → `applyPreviewGuestAttachPrefs(webPreferences, params.partition, PREVIEW_GUEST_PRELOAD_PATH)` (`apps/desktop/electron/preview-guest-preload-entry.ts:2` — “`persist:beam-preview` partition”), plus `window-open-policy.ts` deny-all (see Verified Clean). However the *chat* windows opt into webviews globally, whereas challenge/link-title windows deny permissions/downloads outright (`challenge-window.ts:142-144`). The difference is defense surface, not a demonstrated escape.

**Impact:** if `will-attach-webview` handling is bypassed or mis-partitioned, guest JS gains more capability than a plain `<iframe>`. No bypass was demonstrated.

**Mitigation:** restrict `webviewTag: true` to windows that need it; force `nodeIntegration: false, sandbox: true, webSecurity: true` on all guests (already done for challenge at `challenge-window.ts:120-124`); audit `preview-guest-throttle.ts`/`preview-guest-escape.ts` for every `webviewTag` window; set `devTools: false` in production builds (see O2).

### M2. Delegated subagents auto-approve via config with depth-bounded recursion (Medium, confirmed)

**Location:** `tools/delegate_tool.py:516-520` (depth limit), `tools/delegate_tool_child_run.py:833` (“worker installs a non-interactive approval callback (deny/approve per delegation.subagent_auto_approve)”).

**Path:** parent agent → `delegate_task` (depth capped at `max_spawn_depth`, default 2 in `tools/delegate_tool_progress.py:180`) → child installs approval callback → if `delegation.subagent_auto_approve` is true, child tool calls execute without interactive prompt. Child projects the boundary: leaf role strips `delegate_task, clarify, memory, send_message, cronjob` but keeps `execute_code` (per `tools/AGENTS.md` delegation section). Depth check at `tools/delegate_tool.py:228,516` prevents unbounded recursion, but “no hard ceiling” if operator raises the cap (`delegate_tool.py:520`).

**Impact:** prompt-injected parent intent can launder through children that auto-approve. Not a bypass of the *user’s* approval policy once auto-approve is set — it is the policy working as configured. Risk is that auto-approve is a single boolean covering all child tools.

**Mitigation:** per-tool allowlist for auto-approve; require `subagent_auto_deny` default and explicit deny→approve mapping; surface auto-approve state in the UI; cap `max_spawn_depth` goal in code not config alone.

### M3. Desktop FS IPC is renderer-reachable file operations with `resolveRequestedPathForIpc` hardening (Low, confirmed capability)

**Location:** `apps/desktop/electron/fs-ipc.ts:39-246` — `beam:fs:readDir`, `beam:fs:reveal`, `beam:fs:openDir`, `beam:fs:writeText`, `beam:fs:trash`, `beam:plugin:installDesktop/removeDesktop`.

Hardening verified:
- `writeText` at `fs-ipc.ts:210-231` resolves via `resolveRequestedPathForIpc(expandUserPath(raw))`, requires parent exists, caps content at 1,000,000 chars (`fs-ipc.ts:219-221`).
- `rename` at `fs-ipc.ts:183-204` joins `dirname(src)` + `name`, rejects `.`, `..`, `/`, `\` (`fs-ipc.ts:187`).
- `removeDesktop` at `fs-ipc.ts:176-178` takes folder name, not path.
- `localPluginsRoot` at `fs-ipc.ts:105-114` validates profile name via `DESKTOP_PROFILE_NAME_RE` before joining under `profiles/`.

**Path:** compromised renderer → `beamDesktop` bridge (`preload.ts:28` `contextBridge.exposeInMainWorld('beamDesktop', ...)`) → `ipcRenderer.invoke('beam:fs:writeText', path, content)` → arbitrary file write inside allowed roots, size-capped; `trash` via `shell.trashItem` at `fs-ipc.ts:243` is recoverable.

**Impact:** renderer compromise becomes host file write/delete (recoverable delete). No sandbox escape from renderer was demonstrated; all paths go through the audited resolver.

**Mitigation:** keep `resolveRequestedPathForIpc` as the single choke point; add `webContents` sender-frame validation in `ipcMain.handle` (verify `event.senderFrame` is trusted `file://` renderer, not a webview guest); rate-limit `writeText`/`trash`.

### M4. `devTools: true` + `autoplayPolicy: 'no-user-gesture-required'` in chat windows (Low)

**Location:** `apps/desktop/electron/session-windows.ts:56-58` with rationale comment at `:34-42` (voice wake-word needs autoplay). `devTools: true` has no production gate in the opened range.

**Impact:** local user can inspect renderer and invoke `beamDesktop` IPC directly — intended for dev, but expands privilege for a local attacker with UI access. No remote path.

**Mitigation:** `devTools: app.isPackaged ? false : true`; scope autoplay to voice sessions only.

## Observations (not findings)

### O1. TTS/STT `shell=True` is operator-config execution with quoted placeholders

`tools/tts_command_provider.py:180` `Popen(command, shell=True)` where `command` = `config.get("command")` (`tools/tts_command_provider.py:342`). Placeholders quoted at `:54-60` (`shlex.quote`/`list2cmdline`/single-quote escape). Child env scrubbed at `:168` (`beam_subprocess_env(inherit_credentials=False)`). Model-influenced `text` is a quoted placeholder, not a shell fragment. By design: user’s own `command` is code execution — not a vuln.

### O2. Approval floors are hard blocks, not prompts

`tools/approval_floors.py:1-7` — “Unconditional blocks (hardline, `sudo -S` password piping, `approvals.deny` globs)… run BEFORE yolo / `approvals.mode: off` / cron approve-mode.” User deny globs matched at `approval_floors.py:23-42` over deobfuscated variants (`approval_detection.py` normalization). This is a code-enforced floor, not a prompt instruction. Bypass was NOT demonstrated; yolo only affects the later prompt stage. Destructive operations still require the allowlist/session check at `approval_floors.py:188-195`.

### O3. Prompt-injection scanning is advisory warn-level by design

`tools/threat_patterns.py:1-8` — scopes `all`/`context`/`strict`; “`context` adds … warn-level: that content is not user-authored.” `MAX_SCAN_CHARS = 65_536` at `:17`. Patterns cover `ignore previous instructions` (`:27`), `system prompt override` (`:28`), `html_comment_injection` (`:31`), `role_hijack` (`:41`), C2 vocabulary (`:49-50`). Purpose is detection/logging, not an authorization decision. No evidence was found that a pattern match *grants* permissions — permission derives from registry `check_fn` + approval prompts, not from the scan.

### O4. System-prompt hygiene is code-enforced

`agent/AGENTS.md` invariants: system prompt is byte-stable for a conversation; skill slash commands inject as *user messages*, never system; subdirectory hints append to tool results; context files capped. These are structural code properties, not a prompt asking the model to behave. No “trust the prompt” boundary was found where a tool call is allowed because the prompt says so — tool execution goes through `tools/registry.py` (`tools/AGENTS.md:9-21`: `register()` at import, `handle_function_call()`, `check_fn` TTL-cached per `beam_home_key()`).

## Verified Clean

- **Electron isolation:** `contextIsolation: true, nodeIntegration: false, sandbox: true` at `session-windows.ts:52-55` and `challenge-window.ts:121-122`; preload uses `contextBridge.exposeInMainWorld('beamDesktop', ...)` at `preload.ts:28`, never `nodeIntegration`.
- **Navigation / window.open:** `window-open-policy.ts:70-94` `createWindowOpenHandler` returns `{ action: 'deny' }` unconditionally; only side effect is the hub-origin `openExternalUrl` for http/https/mailto (`window-open-policy.ts:77-84`). CVE-2026-70608 posture documented at `window-open-policy.ts:11-16` — guest `window.open` cannot force the OS browser open. No window is created in the handler.
- **External URL allowlist:** `external-open.ts:71` `SUPPORTED_WEB = ['http:', 'https:', 'mailto:']`; `external-open.ts:131-133` rejects other schemes; local filesystem paths routed through `looksLikeLocalFilesystemPath` + `openLocalPath` audit at `external-open.ts:95-111`; `file:` handled separately at `121-129`.
- **Challenge window (remote content):** `challenge-window.ts:120-144` — `sandbox: true, contextIsolation: true, nodeIntegration: false, webSecurity: true`, own partition `persist:beam-challenge` (`:61`), permissions denied (`:142-144`), downloads cancelled, `will-navigate`/`will-redirect` pinned to portal origin (`:262-275`).
- **CSP on embed host:** `apps/desktop/electron/embed-host.ts:80` `default-src 'none'; frame-src ${PLAYER_ORIGIN}; style-src 'unsafe-inline'` — only YouTube player origin framed.
- **Secret isolation between profiles:** `agent/secret_scope.py` `get_secret` fails closed after `set_multiplex_active` (`agent/AGENTS.md` memory/secret section); children inherit via `copy_context`, not `os.getenv` fallthrough. Spawn-site bug if child raises `UnscopedSecretError` — never an environ fallback.
- **Destructive ops:** `beam:fs:trash` uses `shell.trashItem` (recoverable) at `fs-ipc.ts:243`; `writeText` rejects tree creation (`fs-ipc.ts:223-227` parent must exist).

## Assessment

**Ship?** Yes — track M1 (webview surface) and M2 (auto-approve scoping) as hardening, not blockers.

**Reasoning:** No unauthenticated or prompt-injection-only path to main-process code execution was demonstrated. Electron main windows are isolated and sandboxed; window.open is deny-all by code; FS IPC is resolver-hardened; approval floors are code-enforced before yolo. The highest exposures are intentional capabilities (`webviewTag`, `devTools`, `autoplayPolicy`, `subagent_auto_approve`) that deserve narrowing, not emergency fixes.
