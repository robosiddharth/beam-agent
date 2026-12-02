# CI Asset Repair Report

## Problem
Three GitHub Actions workflows (`.github/workflows/desktop-bundle-smoke.yml`, `install-e2e-macos-run.yml`, `install-e2e-windows-run.yml`) and two installer E2E drivers (`tests/install/macos-desktop-e2e.sh`, `tests/install/windows-e2e.ps1`) referenced `beam-assets.nousresearch.com` / `hermes-assets.nousresearch.com` as default download URLs or comment examples.

## Supported Repository Mechanism
- `.github/workflows/bootstrap-installer-build.yml` builds `Beam-Setup.exe` (Windows x64) and `Beam-Setup.dmg` (macOS arm64) directly in CI and uploads them as workflow artifacts (`Beam-Setup-windows-x64`, `Beam-Setup-macos-arm64`).
- `.github/workflows/desktop-bundled-release.yml:346` derives `public-base` from the operator's `CLOUDFLARE_R2_PUBLIC_URL`.

## Changes Applied
- Removed `beam-assets.nousresearch.com` and `hermes-assets.nousresearch.com` defaults from all 3 workflows and both E2E scripts.
- `macos-desktop-e2e.sh` and `windows-e2e.ps1` now look for pre-staged `Beam-Setup.dmg` / `Beam-Setup.exe` in `$WORK_ROOT` first and fail with an explicit diagnostic if neither a pre-staged binary nor `--dmg-url` / `-SetupExeUrl` is supplied.
- **Limitation:** Full Windows/macOS CI installer E2E legs cannot execute in this local environment without GitHub Actions runners and signed release buckets.
