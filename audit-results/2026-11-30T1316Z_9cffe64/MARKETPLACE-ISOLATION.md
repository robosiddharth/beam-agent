# Marketplace Isolation Report

## Policy Enforcement
The repository-level test [test_marketplace_url_policy.py](file:///E:/hermes-agent-main/hermes-agent-main/tests/beam_cli/test_marketplace_url_policy.py) enforces permanently that:
1. **Only** `https://hermes-agent.nousresearch.com` is permitted, and **exclusively** inside the 4 approved Skills/Plugins Marketplace files:
   - `apps/desktop/electron/hub-iframe-policy.ts`
   - `apps/desktop/electron/main.ts`
   - `apps/desktop/src/app/capabilities/skills/embedded-hub-picker.tsx`
   - `apps/desktop/src/lib/plugin-catalog.ts`
2. `https://nousresearch.github.io` (`BEAM_HUB_FALLBACK_ORIGIN`) was **removed** from application code (`hub-iframe-policy.ts`, `main.ts`, `window-open-policy.test.ts`) and from the `test_marketplace_url_policy.py` allowlist.
3. Zero Nous/Hermes URLs exist in `beam_cli/`, `agent/`, `gateway/`, `tui_gateway/`, or `.github/workflows/`.
4. Backend modules (`beam_cli.web_server`, `beam_cli.plugins`, `beam_cli.skills_hub`, `tui_gateway.methods_plugin_catalog`) import and boot cleanly with zero dependency on external marketplace availability.

## Live Endpoint & Redirect Verification
- `https://hermes-agent.nousresearch.com/` -> `HTTP 200`.
- `https://hermes-agent.nousresearch.com/marketplace?kind=skills&embed=picker` -> `HTTP 200` (`3,347,624` bytes; `embedded-hub-picker.tsx:22` updated to use this directly).
- `https://hermes-agent.nousresearch.com/marketplace?kind=plugins&embed=picker` -> `HTTP 200` (`3,347,624` bytes; `plugin-catalog.ts:27` `CATALOG_PICKER_URL` updated to use this directly instead of `/docs/plugins#embed=picker`, which returned `308` to `/marketplace?kind=plugins` and dropped `#embed=picker`).
- `https://hermes-agent.nousresearch.com/docs/user-guide/features/plugin-catalog` -> `HTTP 200` (`57,662` bytes).
- `https://hermes-agent.nousresearch.com/docs/api/plugins.json` -> `301` redirect to `https://nousresearch.github.io/hermes-agent/docs/api/plugins.json`. `lookupFromFeed` in `apps/desktop/src/lib/plugin-catalog.ts` now validates `response.url` hostname against `CATALOG_ORIGIN` so off-origin redirects fail closed (`unavailable`). Primary plugin lookup uses the backend `plugins.catalog.lookup` RPC against local `plugin-catalog/` YAML files.
- `pytest tests/beam_cli/test_marketplace_url_policy.py -v`: **2 passed**.
- `vitest run --project electron electron/window-open-policy.test.ts`: **12 passed**.
