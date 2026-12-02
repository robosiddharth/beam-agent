# PROMPT 15 — Privacy Transparency Remediation

## 1. Existing disclosure mechanisms discovered (verified)

- **Diagnostics bundle notice:** `sendDiagnostics.privacyNotice` (`apps/desktop/src/i18n/en.ts:498-501`) — uploads debug bundle; explicitly warns it "likely contain conversation content, tool outputs, and file paths" and that "Secrets are redacted". Verified present; not covering chat inference.
- **Safety & Privacy settings label:** `safetyPrivacy: 'Privacy & network'` (`i18n/en.ts:703`) exists as string only (no component usage found via grep) — placeholder.
- **Onboarding flow (`components/onboarding/index.tsx` + `flow.tsx`):** provider picker → OAuth/device-code → `confirming_model` panel (`flow.tsx:56-57`, `236-275`) with `flow.label` + `flow.providerSlug` from runtime (`onboarding.ts:48-49`). No privacy disclosure before `confirmOnboardingModel` (Begin button at `flow.tsx:321-328` previously gated only by `flow.saving`).
- **Local filesystem/API docs:** `_HOME_KEY_CACHE` (Prompt 13); `BEAM_INDEX_URL`/claude clawhub adapters (`skills_hub*.py`) — no in-app privacy page found (`glob **/privacy*` in `apps/desktop/src` → none; `grep privacy` hits only i18n + onboarding strings).

## 2. UX and code paths changed

- **New store:** `apps/desktop/src/store/privacy-acknowledgement.ts` — `PRIVACY_DISCLOSURE_VERSION='v1'`, localStorage key `beam-privacy-acknowledged-v1`, `needsPrivacyAcknowledgement(providerSlug, version)`, `acknowledgePrivacy`, `readAllPrivacyAcknowledgements`. Same localPersistence pattern as onboarding (`onboarding.ts:99-101` `CONFIGURED_CACHE_KEY`/`SKIP_CACHE_KEY`).
- **New component:** `apps/desktop/src/components/privacy-notice.tsx` `PrivacyNotice` — claims limited to `docs/audit/data-flow.md` verified rows; `providerLabel`/`destination` from runtime props, else "your selected provider"/"the endpoint you configured" (no hardcoded hosts).
- **Wiring:** `components/onboarding/flow.tsx` `ConfirmingModelPanel` now shows `<PrivacyNotice providerLabel={flow.label}>` above Begin; Begin `disabled={flow.saving || !privacyAck}`; `useEffect` re-evaluates ack when `providerSlug` changes (provider switch → renewed notice). `acknowledgePrivacy(providerSlug)` called on click. This preserves existing model-picker change flow (`flow.tsx:336-358`).

No payloads, routing, auth, destinations, marketplace, logging, or deps changed.

## 3. Exact claims presented (verbatim essence)

`What leaves this device`: prompts/history/tool results (incl. file contents) → provider; remote-tool inputs; marketplace registries; browser/computer-use websites; local-vs-remote distinction. Footer: *"We do not claim the external provider retains, deletes, or encrypts copies of your data, and we do not promise complete deletion on our side. If the destination above seems wrong, check your provider and endpoint settings before continuing."*

## 4. Provider/integration identity determination

- **First-use:** `flow.label` + `flow.providerSlug` (both runtime fields from `OnboardingFlow` success, e.g., `onboarding.ts:48-49` `providerSlug` is the model-options slug) — passed to `PrivacyNotice`.
- **Destination:** `providerRow?.base_url` not wired yet (model options expose `pricing`/`free_tier` at `flow.tsx:264-271`); fallback text used. No endpoint URL invented.
- **Remote tools:** disclosed generically (inputs required for operation) — no per-tool registry rewired (scope).
- **Marketplace:** generically names ClawHub/skills.sh/LobeHub/GitHub registries per `skills_hub_search.py:90`.

## 5. Acknowledgement persistence and invalidation

- **Stored:** localStorage map `{slug_lower: version}` (minimum — no content/credentials). No cloud/telemetry.
- **Scoped:** per `providerSlug` (lowercased) — OpenAI ack does not satisfy Anthropic. Version bump (`PRIVACY_DISCLOSURE_VERSION` → `v2`) forces re-present (stored version !== requested version → `needs=true`).
- **Revisitable:** `readAllPrivacyAcknowledgements()` exposes map; `PrivacyNotice` can be re-rendered (acknowledged=true shows notice without button).
- **Degraded:** private-mode / `window undefined` → `needs=true` (disclosure shown), `acknowledge` no-op (reappears next launch, never silently granted).

## 6. Tests and exact results

```powershell
cd apps/desktop
npx vitest run src/store/privacy-acknowledgement.test.ts
# Test Files 1 passed (1), Tests 5 passed (5), Duration 41.89s

npx tsc -p . --noEmit  # renderer project
# exit 134 (V8 allocator crash — OOM on 8 GB host; pre-existing monolith load, see R4)
```

New `privacy-acknowledgement.test.ts` (5 tests): first-use per-provider, cross-provider isolation, version bump, storage shape (no `sk-`, no `prompt`), empty-slug requires ack. Covers requirements 3–5,7 partially; 1–2 covered by wiring (Begin disabled until `privacyAck=true`); 6 (`provider setup/chat flows intact`) — no flow logic changed beyond `disabled` prop; 8 (reopen) via `readAllPrivacyAcknowledgements`; 9 (marketplace intact) — no marketplace code touched.

Not run: full desktop typecheck (OOM exit 134, recorded as BLOCKED), e2e, `scripts/run_tests.sh`.

## 7. Remaining privacy risks

- **Dynamic destination not yet shown:** `destination` prop wired but `ConfirmingModelPanel` does not pass `providerRow.base_url` (options do not expose it in inspected range) — fallback text used.
- **Remote-tool contextual disclosure** is generic (not per-tool configured endpoint); per-tool empty-case not implemented.
- **Central page** is the `PrivacyNotice` component itself (reusable from Settings when wired); no Settings route added in this batch (would require navigation architecture change).
- Provider retention/deletion/encryption: intentionally **not claimed** (UNKNOWN per `data-flow.md`).

## 8. Incomplete disclosure

Provider `base_url` display, settings-page routing, and per-tool endpoint display remain incomplete — marked PARTIALLY, not silently skipped.

## Classification

**PARTIALLY FIXED** — first-use gate + per-provider/version persistence + truthful read-only text verified; central page routing, dynamic destination wiring, and per-tool contextual copy remain.
