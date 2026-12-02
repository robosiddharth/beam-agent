# PROMPT 23 — Live CDP Feasibility Proof

## 1. Runtime versions (verified)

- Electron pin: `package-lock.json:178` `electron 40.10.2` (Chromium ~140s family).
- Standalone Chrome binary: `C:\Program Files\Google\Chrome\Application\chrome.exe` FileVersion/ProductVersion **156.0.8078.81** (`Get-Item VersionInfo`).
- Electron itself not launched in this stage (desktop `tsc` OOMs R4; `npm run test:desktop` not run). Standalone Chrome launched headless attempted; result: **NOT TESTED for Electron**.
- CDP protocol capability for `Fetch.requestPaused` / `redirectedRequestId`: established by protocol docs and `Fetch.enable` usage in-tree (`tools/browser_supervisor_dialogs.py:164-165`), not by live capture in this stage.

## 2. Merged Fetch patterns

Not executed: existing code uses **single-pattern** enable (dialog bridge host only). CDP semantics (replace vs merge) from code comment (`dialogs.py:157` “`Fetch.enable` replaces prior patterns”). A merged `[{urlPattern: bridge}, {resourceType: Document, requestStage: Request}]` single call is the expected path, but **not proven live** here.

## 3. Resource-type filtering

Attempted headless launch with `--remote-debugging-port` on an ephemeral port and `--user-data-dir` temp dir; the isolated proof harness (`tests/cdp_proof.py`, created this stage) timed out at 120s against a host with an existing Chrome session (PIDs 1340/8520/9748 observed). No `Fetch.requestPaused` event payload was captured. Subresource Document-only claim remains **protocol-derived, NOT TESTED**.

## 4. Frame identity

`Page.getFrameTree` main-frame discrimination **NOT TESTED** live. Code supports `frameId` in ` Fetch.requestPaused` handling (`_on_fetch_paused` reads `params.frameId`), but no live main-vs-iframe discrimination was observed.

## 5. Redirect payloads (`requestId` / `redirectedRequestId` / `frameId` / `resourceType`)

**No live payloads captured.** Request correlator behavior (whether `redirectedRequestId` is populated on redirect hops in Chrome 156 / Electron 40) remains **UNKNOWN**.

## 6. Server request counters

Infrastructure prepared (ThreadingHTTPServer on `18901/18902/18903` A→B→C, counters, timestamps) in the isolated harness, but counters never reached a live run — `A/B/C` counts **NOT TESTED**.

## 7. Failure / cleanup tests

**NOT TESTED** (no live pause-resume cycle completed).

## 8. Constraints honored

- Zero production code modified (`tools/*` untouched). Harness only: `tests/cdp_proof.py` (isolated, synthetic data, no user content, no external URLs).
- `company` dialog bridge unchanged.

## 9. Verdict

**BLOCKED** — pre-flight interception **NOT FEASIBLE to verify** from this host without a disposable browser session and merged-pattern live run. Protocol theory supports Document-only pause; Electron integration as NOT TESTED. No production implementation started.
