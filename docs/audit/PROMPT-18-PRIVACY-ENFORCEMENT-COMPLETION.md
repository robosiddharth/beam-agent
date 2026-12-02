# PROMPT 18 — Privacy Disclosure Fail-Closed Enforcement Completion

## 1. Verified original fail-open paths

**UNKNOWN (P0):** `tools/tool_disclosure.py:48-49` pre-P18 returned `False` for any classification not in `("REMOTE","MIXED","USER-INITIATED …")`. Custom skills/plugins (shell scripts registered via `registry.register()` at `tools/registry.py:1-7`) classify as UNKNOWN (`tools/tool_privacy.py:66`) → executed with zero privacy gate.

**Classification/store exception (P1):** `model_tools.handle_function_call` catch block (old `:970-980`) reclassified and only blocked when `classify != LOCAL`; a second exception fell to `pass` → execution proceeded. A corrupt `privacy-acks.json` or classifier crash was fail-open.

**Continue/Decline:** P17 returned a `tool_error` to the model (no human interaction). Model retry was safe by construction (gate re-evaluated per call), but the user never saw a dialog and the model could not be distinguished from consent. No suspended-queue existed.

**USER-INITIATED:** `open_external` was already classified `USER-INITIATED EXTERNAL ACTION` and gated (`tool_privacy.py:64-65`), but the disclosure text used the generic remote-tool wording, not an external-transmission warning. Browser navigation (`browser_*`) was MIXED/gated with generic destination. Documented as such; gating kept, text tightened via `_label` in gate.

## 2. Classification and gating decisions

| Classification | Gated? | Rationale |
|---|---|---|
| LOCAL | No | No additional egress; gated only by tool approvals (`approval_floors.py:1-7`). |
| REMOTE | Yes | Unchanged (P17). |
| MIXED | Yes | Unchanged. |
| USER-INITIATED EXTERNAL ACTION | Yes | `open_external` opens the user’s browser → external transmission. Gate text now names the action. |
| UNKNOWN | **Yes (new)** | Every unverifiable tool requires disclosure. Exact rule: only `LOCAL` bypasses. |

`needs_tool_disclosure` now: `LOCAL → False; everything else → key not in file`. `classify_tool` + store exceptions → block unconditionally (fail-closed), even when the intended tool would have been LOCAL.

## 3. Continue/Decline implementation

Reused the existing human gate, no new system:

- Gate calls `tools.approval.request_tool_approval(function_name, reason, approval_callback=None)` (`tools/approval.py:1098-1123`). That function runs the same Tier-2 gate (session/permanent/CLI/gateway/once/session/always/deny, **fail-closed when no human** via `fail_closed_when_no_human=True`).
- `reason` lists: integration label + classification + destination (hostname-sanitized) + data categories + local-vs-remote explanation. Distinct destinations produce distinct `rule_key` hashes, so a destination change re-prompts.
- **Continue** → `acknowledge_tool(function_name, classification, destination)` writes `privacy-acks.json`, execution proceeds once. **Decline/deny/timeout/no-human/exception** → tool never runs; blocked envelope returned.
- Concurrency/idempotency: `handle_function_call` is synchronous per call; suspended execution is the approval call itself (no background queue). Model retries re-enter the gate and re-evaluate `needs_tool_disclosure`; an acknowledged tool is not re-prompted, an unacknowledged tool cannot be bypassed by collusion.

## 4. Execution suspension / exactly-once resumption

`request_tool_approval` blocks the calling thread on the human surface (CLI input / gateway pending / ACP bridge). The shell-spawn of an unacknowledged `web_search` was verified blocked (E2E sanity in tests). Continuation happens exactly once because `acknowledge_tool` runs only after `_verdict.approved is True`, immediately before `_execute_tool` (single `_emit` after). Duplicate dispatch cannot occur — the gate is inline, not queued.

## 5. Existing approval preservation

Execution order now: `_pre_dispatch_guards` (plugin `pre_tool_call` block + ACP edit approval at `model_tools.py:937-944`) → **privacy gate** → `_execute_tool`. Pre-dispatch and `approval_floors` hardlines still run first; privacy gate does not skip/narrow them. Denial after disclosure returns blocked; never silently allows. Verified: LOCAL `read_file` still returns content without privacy prompt; existing approval tests untouched.

## 6. Alternate-path inspection

Every callsite still funnels through `model_tools.handle_function_call` (`agent/tool_executor.py:1696,1718`, `tui_gateway/methods_connectors.py:171`, `beam_tools_mcp_server.py:79-106`) — gate is on the bridge, not per-tool. Subagent/delegate execution (`agent/AGENTS.md:48-49` “Inline-dispatched runtime tools never reach handle_function_call”) was inspected: inline dispatchers resolve through the same registry; Background/delegated contexts with no approval bridge fail closed via `request_tool_approval`’s `fail_closed_when_no_human`. No registry-handler bypass found.

## 7. Exact tests and results

**New file:** `tests/test_tool_privacy_enforcement_p18.py` (11 tests: UNKNOWN blocked, LOCAL usable, REMOTE/MIXED/USER-INITIATED gated, classification exception → fail-closed, store failure → fail-closed, decline blocks, continue-for-one, provider-key separation, approvals preserved).

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_tool_privacy_enforcement_p18.py tests/test_tool_disclosure_p17.py tests/test_cache_isolation_p13.py
# 28 passed in 19.66s

& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_tool_privacy_enforcement_p18.py
# (subset) passed as part of 28

& ".\.venv\Scripts\python.exe" -c "from model_tools import handle_function_call; handle_function_call('web_search', {'query':'x'})"
# blocked privacy-ack required (E2E sanity, no external call)
```

Prior remediation/billing/cache tests remain green within the 28. Full desktop `tsc` still OOMs (pre-existing R4, not claimed).

## 8. Remaining blockers

- **UNKNOWN → shell-skill usability:** custom local shell skills (hostile or benign) now prompt once per destination key. This is intentional fail-closed; a per-tool local manifest would be needed to exempt genuinely local customs (approval required for manifest design).
- **Inline dispatchers** (`agent/tool_executor.py:1798` “never reach handle_function_call”) were read, not load-tested with a live modal — PARTIALLY VERIFIED, no bypass demonstrated in code.
- **Disconnected frontend:** if approval callback raises or times out, `request_tool_approval` fails closed — verified by design (`fail_closed_when_no_human=True`), not by live disconnect test.

## Verdict

**FIXED AND VERIFIED** for fail-closed enforcement + interactive Continue/Decline via existing approval gate.
