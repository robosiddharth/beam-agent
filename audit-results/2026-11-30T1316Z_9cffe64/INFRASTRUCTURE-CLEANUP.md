# Infrastructure Cleanup Report

All unapproved Nous Research / Hermes asset-hosting URLs outside the permitted Skills & Plugins Marketplace (`https://hermes-agent.nousresearch.com`) were removed from CI workflows and installer E2E scripts without inventing replacement domains.

| Previous Location | Previous Purpose | Change Made | Replacement Mechanism | Verification |
| --- | --- | --- | --- | --- |
| `.github/workflows/desktop-bundle-smoke.yml:8` | Comment example for `public-base` | Replaced `https://beam-assets.nousresearch.com/` with `<r2-public-base-url>` | Operator-supplied `public-base` (`CLOUDFLARE_R2_PUBLIC_URL` from `desktop-bundled-release.yml`) | `test_marketplace_url_policy.py` PASSED |
| `.github/workflows/install-e2e-macos-run.yml:54` | Default `dmg-url` | Changed `default` to `''` | Pre-staged `Beam-Setup.dmg` (e.g. from `bootstrap-installer-build.yml`) or explicit caller `dmg-url` | `test_marketplace_url_policy.py` PASSED |
| `.github/workflows/install-e2e-windows-run.yml:79` | Default `setup-exe-url` | Changed `default` to `''` | Pre-staged `Beam-Setup.exe` (e.g. from `bootstrap-installer-build.yml`) or explicit caller `setup-exe-url` | `test_marketplace_url_policy.py` PASSED |
| `tests/install/macos-desktop-e2e.sh:52,199-200` | Fallback `DMG_URL` | Cleared `DMG_URL=""`, renamed local file to `Beam-Setup.dmg`, fail-fast if missing | Pre-staged file or explicit `--dmg-url` | `test_marketplace_url_policy.py` PASSED |
| `tests/install/windows-e2e.ps1:112,987-991` | Fallback `$SetupExeUrl` | Cleared `$SetupExeUrl = ""`, renamed local file to `Beam-Setup.exe`, throw if missing | Pre-staged file or explicit `-SetupExeUrl` | `test_marketplace_url_policy.py` PASSED |
