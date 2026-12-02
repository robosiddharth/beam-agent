# PROMPT 19 — Destination-Aware Acknowledgement Scope

## 1. Original key design (verified)

`tools/tool_disclosure.py:39-42` pre-fix: `key_for(kind, destination) = f"{tool.lower()}|{destination.lower().strip()}|v1"` — raw destination string. Provider ack (`privacy-acknowledgement.ts`) is `{slug_lower: version}` in localStorage, separate backend.

**Flaws verified by reading + failing test:**
- Tool and digest collided only on tool name — two MCP tools to different hosts shared `the MCP server endpoint you configured` string → same key → cross-server ack. `test_concurrent_writes_preserve_all` initially failed (8 threads → 1 entry) because `_save` locked only the write, not the read-modify-write cycle.

## 2. Canonicalization rules (implemented)

`canonical_destination(destination)`:
- URL parse; if `scheme://hostname`, return `scheme://hostname[:port]/path` with lowercased host, non-default port retained, **userinfo/query/fragment stripped**.
- Otherwise lowercased, whitespace-collapsed fallback string.
- `key_for` = `tool|sha256(canonical)|v1` — digest prevents storing raw hosts, secrets appear nowhere. Equivalent forms (`HTTPS://api.Example.COM:443/…?token=…`) normalize identically; `:8443` stays distinguishable.

`read_all` shape unchanged (`{key: {version, classification}}`); migration: old raw keys orphan → require renewed ack (safer than widening scope).

## 3. Per-integration scope policy

| Integration | Scope |
|---|---|
| Remote API / web_search | `(tool, host+port+path)` digest |
| MCP network | `(tool, endpoint canonical)` — stdio never gated (LOCAL) |
| MCP unknown transport | UNKNOWN → gated, generic destination |
| Browser | tool-level MIXED (`browser_*`); browser-ack does not cover `web_extract` (different tool) |
| Computer-use | tool-level MIXED |
| Skills/plugins (shell) | tool name + generic destination (prompt-once); no reliable version/manifeset hash available — see §7 |
| USER-INITIATED | tool-level (open_external) |

## 4. Shell-skill prompt-once policy

UNKNOWN shell skills prompt once per `(skill, destination-digest)` during current install. After ack, no per-invocation prompt (same key). Update/reinstall in-place with same name/destination does **not** invalidate — registry exposes no version/integrity for shell commands (`registry.register()` declarations inspected; no hash field). **Limitation documented.** Invalidation on destination change works (new digest).

## 5. Profile isolation

`_path()` uses `get_beam_home()` (override → `BEAM_HOME` → default, `beam_constants.py:210-219`, pinned home at `:225-257`). No in-memory ack cache (file read per call) → Profile A/B writes go to different files; tests confirm: ack in `tmp/A` not visible under `BEAM_HOME=tmp/B`.

## 6. Storage integrity + concurrency

- Atomic write: tmp file + `Path.replace()` (atomic on Windows/Python). `os.fsync` not added — torn write cannot be interpreted as valid (JSON parse failure → `{}` fail-closed). Corrupt file test passes.
- **Bug fixed:** read-modify-write race (8 threads → 1 entry). Fix: `_FILE_LOCK` held across load+modify+save via `_save_locked`. Multi-process writers still race last-writer-wins (no `FileLock` backend) — documented below.
- Permissions: default ACLs of `BEAM_HOME/.privacy/`; on Windows inherits user profile. Not changed (no DPAPI).

## 7. Privacy-vs-approval separation

Privacy gate (`model_tools.py` after `_pre_dispatch_guards`) predates `_execute_tool` (approvals inside execution). Approval verdict can acknowledge privacy? No — `acknowledge_tool` is called only after `_verdict.approved` from `request_tool_approval`; approval alone never calls `acknowledge_tool`. Provider ack (localStorage `openai`) vs tool ack (file digest key) share no namespace. Retry paths re-evaluate `needs_tool_disclosure` per attempt.

## 8. Exact files changed

- `tools/tool_disclosure.py` — canonicalization `canonical_destination` + `sha256` digest keys + `_FILE_LOCK` read-modify-write lock + `_save_locked` split.
- `tests/test_destination_scope_p19.py` — new, 13 tests.

## 9. Tests and actual results

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_destination_scope_p19.py tests/test_tool_privacy_enforcement_p18.py tests/test_tool_disclosure_p17.py tests/test_cache_isolation_p13.py tests/test_remediation_batch_9.py
# 43 passed in 34.60s (13 P19 + 11 P18 + 10 P17 + 7 P13 + 2 remediation)
```

Cases: same-tool/same-dest reuse; different endpoint re-asks; cross-tool no-collide; `:443` elision; `:8443` distinct; no `token`/`user:pass`/`?`/`#` in stored keys; provider-vs-tool key separation; MCP stdio vs http distinct; profiles isolated; `BEAM_HOME` switch switches scope; malformed JSON fails closed; 8-thread concurrent writes → 8 entries; shell-skill prompt-once; browser ack ≠ extract ack.

Full `tsc` still not claimed (V8 OOM R4).

## 10. Remaining unverified behavior

- Multi-process concurrent ack writers: still last-writer-wins (needs `FileLock` — not added, would be new dep).
- Skill update/reinstall invalidation: no version source — update-sensitive ack **not implemented** (documented limitation).
- Live browser/URL `api_url` scope at `flow.tsx` still uses generic tool destination; per-URL digest needs runtime URL plumbing (next batch).
- Windows file-ACL/DPAPI hardening: documented inheritance only, not tested live.

## Verdict

**PARTIALLY FIXED** — Destination canonicalization, digest keys, profile isolation, malformed-fail-closed, and concurrent-write safety are fixed and verified; multi-process locking, skill-version invalidation, and per-URL scope remain.
