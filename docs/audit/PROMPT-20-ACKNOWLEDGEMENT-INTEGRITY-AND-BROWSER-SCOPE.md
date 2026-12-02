# PROMPT 20 — Acknowledgement Integrity and Browser Scope

## 1. Multi-process race (reproduced)

Pre-fix `acknowledge_tool` (`tools/tool_disclosure.py:94-98`): `data = _load()` under `_FILE_LOCK` only around `_save`, then `data[key] = ...; _save_locked`. Two processes loading `{}` both write one entry each → last-writer-wins. Verified: 8 threads → 1 entry (Prompt 19 test failed before lock fix). `_FILE_LOCK` is `threading.Lock` (process-local) — protects threads only.

## 2. Process-locking design

Reused existing `skill_file_lock` (`tools/skill_usage.py:69-92`): `fcntl.flock` on POSIX, `msvcrt.locking(LK_LOCK,1)` on Windows (requires non-empty lock byte, seeded with `" "`), re-entrant per-thread, OS-released on death. Lock path is stable per home: `_path().parent / "privacy-acks.lock"` (never the data file itself, so atomic `Path.replace()` does not swap the locked inode). Full transaction `load → modify → _save_locked` now runs under both locks; tmp file per `_save_locked` still `.tmp` + `replace` (atomic on Windows/Python). Lock failure raises → `needs_tool_disclosure` path fails closed (test: monkeypatched `skill_file_lock` raising → `needs=True`, no auto-ack). Timeout: `skill_file_lock` blocks indefinitely (existing `LK_LOCK` semantics); bounded-wait variant (`beam_state_common._acquire_db_flock`) not used — documented limitation (hang risk if holder wedges; OS release on crash covers PIDs).

## 3. Skill identity sources (verified)

- Registry: `SkillMeta` (`skills_hub_models.py:26-37`) + `SkillBundle` have `name/identifier/trust_level` only — **no version/hash**.
- Content fingerprint: `skills_guard.content_hash` exists and is used for provenance in `skills_sync_optional.py:23-29`, but shell skills invoked via `terminal` have no registry tool name to bind (`classify_tool("terminal")` returns backend-dependent label). No reliable per-skill version/revision is exposed at tool-call time.
- Fallback implemented: UNKNOWN shell skills are **bounded 24h prompt-once** (`tool_disclosure.py` age check). Same destination within 24h reuses; after 24h, re-prompts. Update within 24h is not detected — explicit limitation.

## 4. Browser origin normalization

New `_origin_of(url)` in `tools/tool_privacy.py`: `scheme://hostname[:port]` with lowercased host, default-port elision (80/443), IPv6 bracket-aware, credentials/query/fragment/path stripped. `classify_tool` for `browser_*` now derives `destination` from `args.url/href` origin when present (fallback generic phrase). `canonical_destination` digest means same origin different paths share one key; different origins/ports differ.

## 5. Capability-specific policy

New `_browser_capability(name, args)` → `navigation` (navigate/snapshot/click/type/scroll/back) vs `upload`/`download` (args contain `upload_path`/`files`/`download_path` or name contains upload/download). Key includes scope: `tool|scope|sha256(canonical)|v1`. Navigation ack (`navigation`) does not satisfy `upload`. Default (no args) = `navigation`.

## 6. Redirect enforcement

No safe central browser interception point exists in inspected `browser_tool.py` (navigation uses CDP directly, redirects followed by Chromium). Current design: destination is the **initial URL origin**; a redirect to a new origin creates a new classification on the *next* tool call (new tool invocation observes the new origin and gates). A single `browser_navigate` that follows a cross-origin redirect internally is **not** re-gated mid-call — documented blocker (would require CDP `Network.requestWillBeSent` hook, out of batch scope).

## 7. Approval / privacy separation

Order preserved in `model_tools.handle_function_call`: `_pre_dispatch_guards` (plugin/edit approval) → privacy gate (which itself calls `request_tool_approval`, never skips it) → `_execute_tool`. Provider ack (localStorage) and tool ack (file digest) share no namespace. `LOCAL` never gated; `UNKNOWN` now gated with 24h expiry.

## 8. Files changed

- `tools/tool_disclosure.py` — `skill_file_lock` integration, `ts` field, UNKNOWN age check.
- `tools/tool_privacy.py` — `_origin_of`, `_browser_capability`, browser destination from args.
- `model_tools.py` — `_scope` plumbed through `_needs`/`_ack_tool`.
- `tests/test_ack_integrity_p20.py` — new, 7 tests.

## 9. Tests (exact results)

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_destination_scope_p19.py tests/test_tool_privacy_enforcement_p18.py tests/test_tool_disclosure_p17.py tests/test_cache_isolation_p13.py tests/test_ack_integrity_p20.py tests/test_remediation_batch_9.py
# 50 passed in 28.95s

& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_ack_integrity_p20.py
# 7 passed in 19.68s (multi-process spawn 4 writers → 4 entries; lock-failure fails closed; origin reuse/distinct; upload≠navigation; unknown e2e blocked)
```

Multi-process via `multiprocessing spawn` (Windows model) — 4 independent writers preserved. Thread tests alone would have passed (P19). POSIX `fcntl` path implemented identically, not live-tested on Linux.

## 10. Remaining unknowns

- Bounded-wait lock timeout not implemented (`skill_file_lock` blocks) — wedged holder hangs ack writes (OS release on crash only).
- Shell-skill update/reinstall invalidation requires manifest version that registry does not expose.
- Redirect mid-navigation not re-gated.
- Full TypeScript typecheck still OOM (exit 134, R4) — not claimed.

## Verdict

**PARTIALLY FIXED** — multi-process integrity, browser origin + capability scope, UNKNOWN 24h bounding, and fail-closed locks are fixed and verified; multi-process timeout, skill-version identity, and redirect mid-call gating remain.
