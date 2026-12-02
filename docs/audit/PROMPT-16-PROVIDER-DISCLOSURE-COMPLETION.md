# PROMPT 16 — Provider Disclosure Completion

## 1. Actual provider destination sources inspected

- **Model options row:** `ModelOptionProvider.api_url` (`apps/shared/src/gateway-contract.generated.ts:803`, built by `beam_cli/inventory.py::build_models_payload`). `ConfirmingModelPanel` already queries `getGlobalModelOptions` (`flow.tsx:259-264`) and finds the row via `options.data.providers.find(slug === flow.providerSlug)` (`flow.tsx:266-268`). `api_url` is the runtime endpoint, not a hardcoded list.
- **Provider identity:** `flow.label` + `flow.providerSlug` (`onboarding.ts:48-49`, populated on OAuth success / API-key save). Local endpoint preset `OPENAI_BASE_URL` with placeholder `http://127.0.0.1:8000/v1` (`onboarding/index.tsx:109-114`) — identity comes from the row, never the display name.
- **Settings:** `config-subpages.ts:42` safety Privacy subpage is config fields (`security.*`); `subpages.ts:60` `safetyPrivacy` label exists with no component. Work done here does not touch config schema.

## 2. How destination identity is determined and sanitized

New `components/privacy-destination.ts`:

- `sanitizeDestinationHost(url)`: `new URL`, allowlist `http:`/`https:` only, return `hostname` only. Strips userinfo, port, path, query, fragment. Invalid FTP/`not-a-url` → `''`.
- `destinationKind`: loopback hosts (`localhost`, `127.0.0.1`, `::1`, `0.0.0.0`, `[::1]`) → `'local'`; other valid hosts → `'remote'`; missing/invalid → `'unknown'`.
- `describeDestination(apiUrl, label)`: local → `"a local endpoint on this machine"`; remote → hostname only (e.g., `api.example.com`); unknown → `"<Label> (the endpoint you configured)"` or `"the endpoint you configured"`.
- `PrivacyNotice` now accepts `apiUrl`; `flow.tsx` passes `providerRow?.api_url`. Settings section passes no `apiUrl` (generic fallback). No external requests are made to discover endpoints.

## 3. Local / remote / unknown distinction

- Only hostname loopback check counts as local (never `name`/`slug` such as “Local”). `LOCAL` requires `http(s)` URL with loopback hostname.
- Custom OpenAI-compatible endpoints (e.g., `https://myhost.example/v1`) → remote hostname display.
- Missing `api_url` (OAuth providers without endpoint, offline cache) → unknown fallback, still names the provider so destination isn't invented.

## 4. Settings navigation changes

- New `app/settings/privacy-settings-section.tsx` `PrivacySettingsSection` — renders shared `PrivacyNotice` read-only (`acknowledged` from stored map, `onAcknowledge={() => {}}` — opening the page never writes ack state).
- Wired into `app/settings/config-settings.tsx` at the existing privacy gate: `showSharedMetrics` (`activeSectionId === 'safety' && subpage === 'privacy'`, line ~318) now renders `<SharedMetricsSettings/>` **and** `<PrivacySettingsSection/>`. No new route, no onboarding reset, no config-schema change. Entry is reachable via Settings → Safety → Privacy (label already `safetyPrivacy`).

## 5. Acknowledgement compatibility results

Prompt 15 design preserved verbatim (`store/privacy-acknowledgement.ts` unchanged): localStorage `beam-privacy-acknowledged-v1`, `{slug_lower: version}`, version gate, per-provider scope. Verified:
- OpenAI ack does not satisfy Anthropic. Version `v2` forces re-present. Store shape contains only slug+version (no prompts/credentials).
- Settings read-only: rendering the section writes nothing (test asserts `localStorage` stays null).

## 6. Exact files changed

- `apps/desktop/src/components/privacy-destination.ts` (new)
- `apps/desktop/src/components/privacy-notice.tsx` (added `apiUrl` prop, derives `where` via `describeDestination`)
- `apps/desktop/src/components/onboarding/flow.tsx` (passes `apiUrl={providerRow?.api_url}` to `PrivacyNotice`)
- `apps/desktop/src/app/settings/privacy-settings-section.tsx` (new)
- `apps/desktop/src/app/settings/config-settings.tsx` (import + one `<PrivacySettingsSection/>` line alongside `SharedMetricsSettings`)
- `apps/desktop/src/components/privacy-destination.test.ts` (new, 5 tests)
- `apps/desktop/src/app/settings/privacy-settings-section.test.tsx` (new, 2 tests)
- Prior Prompt 15 files unchanged: `store/privacy-acknowledgement.ts`, `store/privacy-acknowledgement.test.ts`

## 7. Tests and exact verification results

```powershell
cd apps/desktop
npx vitest run src/store/privacy-acknowledgement.test.ts src/components/privacy-destination.test.ts src/app/settings/privacy-settings-section.test.tsx
# 3 files, 12 tests passed (5 store + 5 destination + 2 settings). 18.55s

npx eslint src/store/privacy-acknowledgement.ts src/components/privacy-destination.ts \
  src/components/privacy-notice.tsx src/components/onboarding/flow.tsx \
  src/app/settings/privacy-settings-section.tsx src/app/settings/config-settings.tsx \
  src/components/privacy-destination.test.ts src/app/settings/privacy-settings-section.test.tsx \
  src/store/privacy-acknowledgement.test.ts
# exit 0 after --fix (curly/padding auto-fix)

npx tsc -p . --noEmit
# exit 134 OOM (V8 allocator) — pre-existing desktop monolith (R4), NOT a type error
# Targeted --ignoreConfig variant: TS2874 false positives (project JSX config not loaded). Documented, not suppressed.
```

Provider destination cases covered: remote hostname-only + secret stripping; loopback local; custom host; `ftp:`/`not-a-url`/missing → fallback; path/query/fragment never displayed. Settings: notice renders, no write on open. Prior 5 store tests still pass.

## 8. Remaining limitations

- `providerRow.api_url` may be `null` for OAuth-only providers without enumerated endpoint — fallback language used (correct, not invented).
- Settings section shows generic destination (no per-provider `api_url` lookup in Settings; would require a model-options query — deferred to avoid extra fetch).
- Remote-tool-specific disclosures explicitly out of scope (separate follow-up).

## Classification

**FIXED AND VERIFIED** for the two Prompt 15 items (dynamic destination + permanent Settings entry). Remote-tool disclosure remains separate.
