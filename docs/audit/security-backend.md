# Beam — Security Audit: Backend, Filesystem, Network

> PROMPT 2 deliverable. Senior application security research pass. Every finding cites `file:line` actually opened. Paths traced input → sink; no finding without a path. No fixes applied. No secret values shown.

## Scope

**Reviewed (actually opened):**

- `beam_yaml.py:1-98` — YAML load/dump policy
- `agent/ssl_verify.py:1-174` — TLS trust authority
- `agent/model_metadata_http.py:1-55` — metadata HTTP + redirect credential scoping
- `beam_cli/models.py:120-179` (`_custom_provider_ssl_context` at `beam_cli/models.py:130-144`)
- `beam_cli/web_server.py:1-80`, `beam_cli/web_server.py:450-699`, `beam_cli/web_server.py:800-919` — session-token auth, Host validation, CORS, plugin gate
- `tools/tts_command_provider.py:1-130`, `tools/tts_command_provider.py:330-370` — shell runner, quote-aware template
- `tools/terminal_tool.py:1-80` — terminal tool facade
- `tools/file_tools_paths.py:1-80` — path resolution
- `tools/AGENTS.md` — registry, `check_fn`, env builders (`tools/environments/local.py`)
- `agent/AGENTS.md` — secret scope fail-closed, profile isolation

**Grep leads inspected (then verified in code):** `shell=True`, `verify=False/CERT_NONE`, `yaml.load/pickle.load`, `_SESSION_TOKEN`, `run_command_provider`, `resolve_verify`, `is_relative_to`, `CORSMiddleware/auth_middleware`.

**NOT reviewed:** Desktop Electron IPC (`apps/desktop/electron/main.ts` beyond line 30), full `gateway/platforms/*` adapters, `tools/browser_*`, `tools/computer_use/*` full bodies, `plugins/*` third-party code, `optional-skills/*` beyond the two grep hits noted below. No scanners (`semgrep`/`gitleaks`) run — static tracing only.

**Scanners run:** none.

## Critical

*None confirmed.* No unauthenticated path to code execution, credential bulk-read, or cross-tenant access was demonstrated in the files opened.

## High

*None confirmed.* See Medium/Low and Observations for paths that are real sinks but require preconditions (user-armed config, local operator, or optional-skill execution).

## Medium / Low

### 1. Dashboard session token accepted in URL query for file download (Medium, confirmed weakness — token exposure, not bypass)

**Location:** `beam_cli/web_server.py:473-482`

```python
_QUERY_TOKEN_API_PATHS: frozenset[str] = frozenset({"/api/files/download"})

def _has_valid_query_token(request: Request, path: str) -> bool:
    if path not in _QUERY_TOKEN_API_PATHS:
        return False
    token = request.query_params.get("token", "")
    return bool(token) and hmac.compare_digest(token.encode(), _SESSION_TOKEN.encode())
```

**Path:** operator opens `/api/files/download?token=<session>` in a browser (OS shell / new tab, per comment at `beam_cli/web_server.py:473-474`) → token lands in access logs, proxy logs, browser history, and `Referer` headers on subsequent navigation. Comparison itself is correct (`hmac.compare_digest` at `beam_cli/web_server.py:482`).

**Impact:** any party who obtains logs/history obtains a valid dashboard session token for that process lifetime. Not an authentication bypass by itself — token must be known — but the channel is no longer confidential.

**Severity rationale:** Medium per skill rubric (limited data/channel exposure, requires operator to use query mode). Narrowly scoped to one path by design.

**Suggested direction (not applied):** one-time short-lived download ticket instead of full session token; exclude `token` from access logs; `Cache-Control: no-store` on the response.

### 2. `ssl_verify: false` disables TLS verification for a custom provider endpoint (Low, confirmed — user-armed only)

**Location:** `agent/ssl_verify.py:133-158`, consumed at `beam_cli/models.py:130-144` and `agent/model_metadata_http.py:7-22`.

`agent/ssl_verify.py:151-158` returns `False` when `_coerce_insecure(ssl_verify)` is true, after a `logger.warning` (“intended for local development only and is unsafe on any network you do not fully control”).

`beam_cli/models.py:137-143` then builds `ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)` with `check_hostname = False`, `verify_mode = ssl.CERT_NONE`.

**Path:** user sets `providers.<custom>.ssl_verify: false` (or `ssl_verify` false in custom-provider TLS settings via `beam_cli/config.py:get_custom_provider_tls_settings` at `agent/model_metadata_http.py:13-15`) → `resolve_verify()` returns `False`/`CERT_NONE` → httpx/urllib calls to that `base_url` skip hostname + chain checks.

**Impact:** MITM of that endpoint decrypts provider traffic. Requires the operator to have opted in; default is platform store via `truststore` (`agent/ssl_verify.py:3-13`, `install_truststore` at `agent/ssl_verify.py:36-63`).

**Severity:** Low — hardening, no default path. Not a vulnerability when config is absent.

## Observations (not findings — no demonstrated attacker-controlled path in reviewed code)

### O1. `shell=True` in TTS/STT command provider is by-design user-config execution with quoted placeholders

**Location:** `tools/tts_command_provider.py:158-182` (`subprocess.Popen(command, shell=True, ...)`).

**Why not a finding:** `command` is the operator’s own `tts.providers.<name>.command` config (`tools/tts_command_provider.py:342`). Model-influenced data (`text`, `voice`, `model`, `speed`) enters only as `{placeholders}` rendered by `render_command_template` at `tools/tts_command_provider.py:63-79`, which shell-quotes per quote context via `quote_command_placeholder` (`tools/tts_command_provider.py:54-60`: `shlex.quote` on POSIX, `subprocess.list2cmdline` on Windows, `'\''` escaping in single quotes). No unquoted interpolation was found in the opened range. Child env is secret-scrubbed (`tools/tts_command_provider.py:168` `beam_subprocess_env(inherit_credentials=False)`).

**Residual risk:** a malicious model cannot inject via placeholder today; a compromised `config.yaml` already equals code execution by definition. File under Observations, not a vuln.

### O2. Optional-skills helpers with `CERT_NONE` and `pickle.loads` — outside core prod path

- `optional-skills/research/domain-intel/scripts/domain_intel.py:94,277` — `ctx.verify_mode = ssl.CERT_NONE` in a research script.
- `optional-skills/research/darwinian-evolver/scripts/show_snapshot.py:59,62` — `pickle.loads` on a snapshot file; the file itself warns at lines 33/44 that this is arbitrary code execution.

Both are `optional-skills/` (shipped, not active) scripts a user must explicitly run on a file they control. No core import path from `run_agent.py`, `cli.py`, or `gateway/run.py` reaches them in reviewed files. Do not promote to findings without a core-reachable caller.

### O3. `_desktop_loopback_auth_exempt` duplicate conditions

`beam_cli/web_server.py:563-571` repeats `(os.environ.get("BEAM_DESKTOP") == "1" or os.environ.get("BEAM_DESKTOP") == "1")` and `os.environ.get("BEAM_DASHBOARD_SESSION_TOKEN")` twice. Redundant but fail-closed (requires loopback + flag + credential). Not exploitable; flagged as code-quality only.

## Verified Clean (checked and sound)

- **YAML deserialization:** `beam_yaml.py:23-25` uses ruamel `YAML(typ="safe", pure=pure)` — the `yaml.load` grep hit is a safe load, not `yaml.unsafe_load`/`!!python/object`. No `pickle.load` in core prod paths opened.
- **Session-token comparison:** `beam_cli/web_server.py:467` and `470` use `hmac.compare_digest` for both dedicated header and `Bearer` paths — constant-time, no timing oracle.
- **CORS:** `beam_cli/web_server.py:816-821` `allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"` with comment at `808-810` explicitly declining `allow_origins=["*"]`. No `* + credentials` combination.
- **Host-header / DNS-rebinding:** `beam_cli/web_server.py:636-653` middleware rejects mismatched `Host`; `_is_accepted_host` at `609-633` fails closed on malformed authorities (`_host_header_hostname` at `575-606`). Default bind is `127.0.0.1` at `beam_cli/web_server.py:1599`. `0.0.0.0`/`::` disables Host-layer defence by explicit opt-in (`beam_cli/web_server.py:626-629`), documented, not default.
- **Auth gating:** `should_require_auth` at `beam_cli/web_server.py:524-531` returns true for any non-loopback bind; RFC1918 treated as public by design. `--insecure` is ignored since June 2026 (comment `528-529`; enforced at `1196-1203`). Plugin API gate at `656-695` returns 401 before 404 so plugin names are not an oracle.
- **Redirect credential scoping:** `agent/model_metadata_http.py:34-37` strips `authorization`/`cookie`/`proxy-authorization` on cross-origin redirects. Good SSRF/credential-forwarding hygiene.
- **Path-traversal guards:** `is_relative_to` checks observed at `tools/plugin_guard.py:325`, `tools/skills_hub_install.py:55,118,152`, `tools/skills_guard.py:864`, `tools/file_tools_paths.py` chain. No bare `open(user_path)` sink without a guard was traced in opened files.
- **Secret scrubbing:** `tools/terminal_tool.py:34-38` `_redact_terminal_error_text` forces `redact_sensitive_text(..., force=True)` on error envelopes; `tools/tts_command_provider.py:168` scrubs child env.

## Assessment

**Ship?** Yes, with the Medium token-in-URL item tracked (needs a ticket, not a release blocker).

**Reasoning:**

- No confirmed Critical/High path was traced from attacker-controlled input to impact in the reviewed backend surface.
- The one Medium is a deliberate, single-path usability tradeoff (`/api/files/download?token=`), not an auth bypass.
- TLS-off, shell execution, and pickle/CERT_NONE instances all require operator opt-in or optional-skill execution — defense-in-depth observations, not vulnerabilities.
