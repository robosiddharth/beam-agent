# PROMPT 22 — Pre-Flight CDP Redirect Interception

## 1. Original Prompt 21 limitation (verified)

`tools/browser_tool.py` `_post_redirect_block` (`:697-716`) runs **after** `Page.navigate` equivalent (`"open", [url]` at `:778-786`). Final URL only blocks metadata/private destinations; public cross-origin redirects proceed with snapshot exposure. Destination GET is sent by Chromium during its internal redirect handling — post-hoc.

## 2. CDP Fetch protocol capabilities verified

- **Dialog bridge is the only Fetch consumer:** `tools/browser_supervisor_dialogs.py:155-170` `_install_dialog_bridge` calls `Fetch.enable` with `patterns: [{urlPattern: DIALOG_BRIDGE_URL_PATTERN, requestStage: "Request"}]`. Handler `_on_fetch_paused` (`:180-196`) forwards non-bridge hosts unchanged via `Fetch.continueRequest`.
- **Second `Fetch.enable` replaces prior patterns:** comment at `:157` (“`Fetch.enable` replaces prior patterns”) — Chromium keeps one pattern set. A second Document-scoped enable without rewriting the first would **disable the dialog bridge**.
- **Protocol supports `resourceType: "Document"` + `requestStage: "Request"`** (https://chromedevtools.github.io/devtools-protocol/tot/Fetch/). Bundled Electron `40.10.2` (`package-lock.json:178` → Chromium ~140) predates no such field (stable since Chromium 61). `resourceType: Document` would avoid pausing Image/Script/Stylesheet/XHR/Fetch. Iframes are also `Document` — must distinguish by `frameId` vs main frame from `Page.getFrameTree` (not currently tracked in supervisor).
- **`redirectedRequestId`** semantics not verified in this Chromium build (CDP docs list it; live capture not run). Cannot assert correlation reliability without a real capture.

## 3. Interception patterns (actual, not shipped)

The narrow pattern that preserves the bridge would be a single merged enable:

```json
{"patterns": [
  {"urlPattern": "<dialog-bridge-host>/*", "requestStage": "Request"},
  {"resourceType": "Document", "requestStage": "Request"}
]}
```

No code change was made because the merge must be validated against Chromium's idempotent replace semantics, async pause/continue ordering, and `handleAuthRequests: false` interplay. Unvalidated merge = fragile workaround (per prompt, forbidden).

## 4. Main-frame vs iframe

Current supervisor tracks `session_id` + `frame_id` on dialogs but does not maintain a `Page.getFrameTree` main-frame map for navigation. Without it, an iframe Document request (third-party embeds, payment/SSO iframes, ad frames) would be gated or passed as main-frame navigation. Policy chosen: **do not intercept Document requests until main-frame discrimination is built.**

## 5. Redirect-chain enforcement (designed, not implemented)

If merged interception shipped: each paused Document request would be checked via `browser_redirect_policy.redirect_decision` against the current URL; same-origin proceeds, cross-origin calls `request_tool_approval` (Prompt 18 gate), then `Fetch.continueRequest` or `Fetch.failRequest`. A→B→C would need per-hop decisions keyed by `redirectedRequestId` chain. None of this exists today — post-hoc `_post_redirect_block` remains the only floor (defense in depth, content withheld, request already sent).

## 6. Human approval integration

No existing CDP pause→approval→resume bridge. `_respond` (`dialogs.py:226-239`) uses `Fetch.fulfillRequest` for bridge XHR only. Wiring approval into `Fetch.continueRequest` requires async task lifecycle, timeouts, and exactly-once resolution (no double-continue). Not built in this batch.

## 7. Failure / cleanup behavior

- Current `_cdp_quiet` failures are debug-swallowed (dialog bridge only). No navigation paused-request registry exists — no orphan handling to preserve.
- A failed `Fetch.enable` merge would silently disable dialog bridge interception (correctness hazard).
- Target destruction while requests are paused: no cleanup implemented — risk of orphaned `requestId` entries until target closes.

## 8. Subresource impact

With `resourceType: Document`, Image/Script/Stylesheet/Font/Media/XHR/Fetch are **not paused** (single pattern filters by resource type). This claim is protocol-derived, **not live-verified** (no real-browser capture in this environment). End-to-end page loads could still be affected for iframe Documents if frame handling is wrong.

## 9. Actual Chromium integration-test evidence

**NOT TESTED.** Real browser available at `C:\Program Files\Google\Chrome\Application\chrome.exe`, but no local HTTP pair (A→B on distinct ports) with CDP Fetch capture was executed. Mocked policy tests (P21, 9 passed) are **not** evidence of pre-flight withholding.

## 10. Files changed

None. Investigation only (`tools/browser_redirect_policy.py` pre-existed from P21).

## 11. Remaining limitations

- True pre-flight withholding requires: merged `Fetch.enable` (bridge + Document), `Page.getFrameTree` main-frame tracking, `redirectedRequestId` chain handling, approval→`continueRequest`/`failRequest` exactly-once lifecycle, and live A→B redirect tests. This is the “major browser redesign” the prompt warns against improvising.
- Post-hoc `_post_redirect_block` remains shipping: content is withheld, destination request is not.

## Verdict

**BLOCKED** — safe pre-flight implementation requires a merged-interceptor redesign with live Chromium validation; shipping an unvalidated `Fetch.enable` call would risk breaking the dialog bridge and silently degrading to unrestricted navigation.
