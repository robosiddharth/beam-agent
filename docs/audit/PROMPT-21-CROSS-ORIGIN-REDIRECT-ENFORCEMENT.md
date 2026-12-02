# PROMPT 21 — Cross-Origin Browser Redirect Privacy Enforcement

## 1. Original redirect vulnerability (reproduced)

`tools/browser_tool.py` `browser_navigate` at `:748-799` called `_post_redirect_block` (`:697-716`) which checked **only** cloud-metadata and private-address floors. A public cross-origin redirect (`example.com` → `evil.com`) passed `final_url != url` yet returned `None` → navigation succeeded with no destination acknowledgement. Prompt 12/20 described this as “not re-gated” — accurate. The browser had already followed the redirect (Chromium internal 3xx handling), so the destination GET was sent before any check.

## 2. Actual CDP interception mechanism (verified)

**CDP Fetch is available but dialog-scoped.** `tools/browser_supervisor_dialogs.py:155-167` `_install_dialog_bridge` runs `Fetch.enable` with `patterns: [{urlPattern: DIALOG_BRIDGE_URL_PATTERN, requestStage: "Request"}]` — only the dialog-bridge host. Handler `_on_fetch_paused` at `:180-196` inspects `request.url`; non-bridge requests are `Fetch.continueRequest` passthrough (`:188-191`). Redirect **responses** (3xx with `Location`) are not paused. `Page.navigate` is exposed via `browser_cdp_tool.py:27` allowlist but has no request interception.

**Verification:** `grep Fetch.enable|requestIntercepted|Page.navigate` found only those dialog-bridge uses. No `Network.requestWillBeSentExtraInfo`, no `Page.setRequestInterception`, no per-redirect fail.

## 3. Redirect sequence and enforcement guarantee

Implemented sequence is now:

`initial navigate → browser follows redirect (Chromium internal) → final_url resolved → _post_redirect_block privacy gate (this batch) → snapshot/abort`

**Guarantee achieved:** content/snapshot of an unacknowledged cross-origin destination never reaches the agent (page forced to `about:blank`, blocked JSON returned). **Guarantee NOT achieved:** the destination's initial GET is **not withheld** — it was sent during the internal redirect before the gate ran. True pre-flight withholding (Fetch response interception) would require widening `Fetch.enable` to all URLs (every subresource paused — performance/UX overhaul) or per-navigation interception wiring, which is a major browser redesign. Documented as BLOCKED below. The report does not claim otherwise.

## 4. Same-origin / cross-origin policy

`tools/browser_redirect_policy.py` (new, pure):

- `redirect_decision(initial, final)`: same-origin (`scheme://hostname[:effectivePort]`, lowercased, default ports 80/443 elided) → `allow`; any scheme/host/port change → `require_ack`; non-http(s) → `require_ack`.
- `resolve_redirect_destination(base, location)` via `urljoin` (relative-safe).
- `_post_redirect_block` now consults it: if `allow` → `return None` (proceeds, no prompt every hop); else block + `about:blank`. Previously acknowledged destinations proceed (gate sits after `handle_function_call` privacy gate, which checks the per-origin ack).

## 5. Request data-handling findings

What the browser transmits on redirect depends on Chromium's handling of 301/302/303/307/308 (method rewriting, cookie scoping, referer trimming) — verified only insofar as `browser_navigate`'s call chain (`Page.navigate` equivalent via `_run_browser_command(..., "open", [url])` at `browser_tool.py:778`) leaves it to Chromium. No `Authorization` header mutation added. Cookie forwarding is Chromium-scoped (same-origin by default). Referrer is server-supplied. No testing of POST bodies or cookie leakage across origins was performed in this batch (no live browser). Upload/download scopes remain separated by capability key (P20): nav ack does not cover `upload`/`download` capabilities.

## 6. Human approval and privacy acknowledgement integration

The post-redirect block does **not** prompt interactively (it is post-hoc). Re-acknowledgement happens on the next user-initiated `browser_navigate` to that origin via the P17/18 `handle_function_call` gate (`request_tool_approval`). Tier-2/delegation approvals, `fail_closed_when_no_human`, and Prompt 18 UNKNOWN enforcement are untouched. Model cannot self-acknowledge: both gates derive approval only from the human surface.

## 7. Failure / cancellation behavior

- `final_url == url` or empty → `return None` (no-op).
- Interception failure (`redirect_decision` throws or imports missing) → fail-closed block (`require_ack` path) — never allow.
- After block, browser stays on `about:blank`; user must originate a fresh navigate (which will prompt if unacknowledged).
- Cancel/interrupt of a navigate still cleans up via the existing session reaper; no new tasks spawned.

## 8. Files changed

- `tools/browser_redirect_policy.py` (new, 40 lines, pure).
- `tools/browser_tool.py` `_post_redirect_block` — added cross-origin privacy floor (8 lines + docstring tweak).
- `tests/test_redirect_policy_p21.py` (new, 9 tests).

No provider routing, payloads, auth, marketplace, deps, or R2 harness touched.

## 9. Unit and real-browser verification results

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_redirect_policy_p21.py
# 9 passed in 1.44s

& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_tool_disclosure_p17.py tests/test_tool_privacy_enforcement_p18.py tests/test_destination_scope_p19.py tests/test_ack_integrity_p20.py tests/test_cache_isolation_p13.py
# 48 passed in 22.28s
```

Unit coverage: same-origin allow; cross-origin/scheme/port require ack; default-port elision; IDN lowercase; relative resolve; chain per-hop; safe display strips secrets. **Mocked event-only — real CDP redirect interception NOT exercised** (no live Chromium in this batch; destination-request withholding NOT demonstrated live).

## 10. Remaining risks / limitations

- **Withholding not achieved:** the only in-batch interception is post-hoc (`_post_redirect_block`). First GET to an unacknowledged origin happens before the privacy decision. True Fetch response interception is BLOCKED on the dialog-bridge-scoped interceptor redesign (performance + UX + subresource handling).
- **Loop:** no loop counter in post-redirect block (infinite same-origin redirect loops rely on Chromium/`_get_open_command_timeout`); cross-origin always blocks, so no agent-level infinite loop.
- **Concurrent sessions:** per-session `nav_session_key` isolation verified in code; multi-session shared ack file still relies on P20 OS lock (separate file namespace per home).
- Full desktop `tsc` still OOMs (pre-existing R4) — not claimed.

## Verdict

**PARTIALLY FIXED** — post-hoc cross-origin privacy floor + deterministic policy + tests verified; true pre-flight CDP withholding is **BLOCKED** on the browser redesign (documented).
