/**
 * Electron-free remote SSH installer & repair driver.
 *
 * Installs or repairs Beam on a Linux/macOS SSH host using a pinned commit
 * of `scripts/install.sh --non-interactive --gateway-service --commit <sha>`,
 * verifies the `.beam-bootstrap-complete` marker + private launcher + gateway
 * service, and generates the copy-paste PowerShell script for Windows remotes.
 */

import { expandRemotePath, shq } from './remote-lifecycle'

export type RemoteInstallStage = 'preflight' | 'download' | 'install' | 'verify' | 'complete'
export type RemoteInstallStatus = 'not_installed' | 'installing' | 'service_running' | 'needs_attention'

export interface RemoteInstallProgress {
  connectionId: string
  stage: RemoteInstallStage
  message: string
}

export interface RemoteSshExecutor {
  exec: (command: string, options?: { timeoutMs?: number; signal?: AbortSignal }) => Promise<string>
}

export interface RemoteInstallOptions {
  connectionId: string
  commit: string
  installDir?: string
  beamHome?: string
  signal?: AbortSignal
  onProgress?: (progress: RemoteInstallProgress) => void
}

export interface RemoteInstallResult {
  ok: boolean
  status: RemoteInstallStatus
  launcher?: string
  installRoot?: string
  pinnedCommit?: string
  version?: string
  error?: string
}

const COMMIT_SHA_RE = /^[0-9a-f]{7,40}$/i
const REPO_RAW_BASE = 'https://raw.githubusercontent.com/robosiddharth/beam-agent'
const DEFAULT_INSTALL_DIR = '~/.beam/beam-agent'

const inFlightInstalls = new Map<string, Promise<RemoteInstallResult>>()

export function assertPinnedCommit(commit: string): string {
  const trimmed = String(commit || '').trim()
  if (!COMMIT_SHA_RE.test(trimmed)) {
    throw new Error(`Invalid pinned commit SHA: ${trimmed || '(empty)'}`)
  }
  return trimmed
}

export function buildLinuxManualInstallCommand(commit: string, installDir = DEFAULT_INSTALL_DIR): string {
  const sha = assertPinnedCommit(commit)
  const url = `${REPO_RAW_BASE}/${sha}/scripts/install.sh`
  return `curl -fsSL ${shq(url)} | bash -s -- --non-interactive --gateway-service --commit ${shq(sha)} --dir ${shq(installDir)}`
}

export function buildWindowsManualInstallScript(commit: string, installDir = '$env:USERPROFILE\\.beam\\beam-agent'): string {
  const sha = assertPinnedCommit(commit)
  const url = `${REPO_RAW_BASE}/${sha}/scripts/install.ps1`
  return [
    '# Beam Agent — Windows Remote Gateway Setup (private launcher only, no PATH writes)',
    `$ErrorActionPreference = 'Stop'`,
    `$Commit = '${sha}'`,
    `$InstallDir = "${installDir}"`,
    `$Installer = Join-Path $env:TEMP "beam-install-$Commit.ps1"`,
    `try {`,
    `  Write-Host "[1/4] Downloading pinned installer ($Commit)..."`,
    `  Invoke-WebRequest -UseBasicParsing -Uri "${url}" -OutFile $Installer`,
    `  Write-Host "[2/4] Running non-interactive install (private launcher only)..."`,
    `  & powershell -NoProfile -ExecutionPolicy Bypass -File $Installer -NonInteractive -Commit $Commit -InstallDir $InstallDir`,
    `  if ($LASTEXITCODE -ne 0) { throw "Installer exited with code $LASTEXITCODE" }`,
    `  $Launcher = Join-Path $InstallDir ".beam\\bin\\beam.exe"`,
    `  if (-not (Test-Path $Launcher)) { $Launcher = Join-Path $InstallDir ".beam\\bin\\beam.cmd" }`,
    `  if (-not (Test-Path $Launcher)) { throw "Private launcher missing at $Launcher" }`,
    `  Write-Host "[3/4] Installing and starting gateway service..."`,
    `  & $Launcher gateway install --if-missing --start-now`,
    `  if ($LASTEXITCODE -ne 0) { throw "Gateway service install failed with code $LASTEXITCODE" }`,
    `  Write-Host "[4/4] Verifying gateway status..."`,
    `  & $Launcher gateway status`,
    `  Write-Host "PASS: Beam gateway installed at $InstallDir (private launcher: $Launcher)"`,
    `} catch {`,
    `  Write-Host "FAIL: $($_.Exception.Message)" -ForegroundColor Red`,
    `  exit 1`,
    `} finally {`,
    `  Remove-Item -Force -ErrorAction SilentlyContinue $Installer`,
    `}`
  ].join('\n')
}

export function buildPinnedInstallCommand(commit: string, installDir = DEFAULT_INSTALL_DIR, beamHome?: string): string {
  const sha = assertPinnedCommit(commit)
  const url = `${REPO_RAW_BASE}/${sha}/scripts/install.sh`
  const dirExpr = expandRemotePath(installDir)
  const args = ['--non-interactive', '--gateway-service', '--commit', shq(sha), '--dir', dirExpr]
  if (beamHome) {
    args.push('--beam-home', expandRemotePath(beamHome))
  }
  return `curl -fsSL ${shq(url)} | bash -s -- ${args.join(' ')}`
}

async function runInstallFlow(ssh: RemoteSshExecutor, options: RemoteInstallOptions): Promise<RemoteInstallResult> {
  const emit = (stage: RemoteInstallStage, message: string) => {
    options.onProgress?.({ connectionId: options.connectionId, stage, message })
  }

  const sha = assertPinnedCommit(options.commit)
  const installDir = options.installDir || DEFAULT_INSTALL_DIR
  const dirExpr = expandRemotePath(installDir)

  emit('preflight', 'Checking remote OS, git, and curl...')
  const preflight = await ssh.exec('uname -s && command -v git >/dev/null && command -v curl >/dev/null && echo PREFLIGHT_OK', {
    timeoutMs: 15_000,
    signal: options.signal
  })
  if (!preflight.includes('PREFLIGHT_OK')) {
    return { ok: false, status: 'needs_attention', error: 'Remote host requires Linux or macOS with git and curl.' }
  }
  if (/MINGW|MSYS|CYGWIN|Windows/i.test(preflight)) {
    return {
      ok: false,
      status: 'needs_attention',
      error: 'Windows remotes require the copy-paste PowerShell setup script (Install manually).'
    }
  }

  emit('download', `Installing pinned Beam runtime (${sha.slice(0, 8)})...`)
  emit('install', 'Running non-interactive installer and registering gateway service...')
  const cmd = buildPinnedInstallCommand(sha, installDir, options.beamHome)
  await ssh.exec(cmd, { timeoutMs: 10 * 60_000, signal: options.signal })

  emit('verify', 'Verifying bootstrap marker and gateway service...')
  const markerRaw = await ssh.exec(`cat ${dirExpr}/.beam-bootstrap-complete`, {
    timeoutMs: 15_000,
    signal: options.signal
  })
  const marker = JSON.parse(markerRaw.trim()) as Record<string, unknown>
  const launcher = typeof marker.launcher === 'string' && marker.launcher ? marker.launcher : `${installDir}/.beam/bin/beam`
  const launcherExpr = expandRemotePath(launcher)
  await ssh.exec(`${launcherExpr} gateway status`, { timeoutMs: 20_000, signal: options.signal })

  emit('complete', 'Beam gateway service is installed and running.')
  return {
    ok: true,
    status: 'service_running',
    launcher,
    installRoot: typeof marker.installRoot === 'string' ? marker.installRoot : installDir,
    pinnedCommit: typeof marker.pinnedCommit === 'string' ? marker.pinnedCommit : sha,
    version: typeof marker.version === 'string' ? marker.version : undefined
  }
}

export function installRemoteBeam(ssh: RemoteSshExecutor, options: RemoteInstallOptions): Promise<RemoteInstallResult> {
  const existing = inFlightInstalls.get(options.connectionId)
  if (existing) {
    return existing
  }
  const promise = runInstallFlow(ssh, options)
    .catch((err: unknown): RemoteInstallResult => ({
      ok: false,
      status: 'needs_attention',
      error: err instanceof Error ? err.message : String(err)
    }))
    .finally(() => {
      inFlightInstalls.delete(options.connectionId)
    })
  inFlightInstalls.set(options.connectionId, promise)
  return promise
}

export function repairRemoteBeam(ssh: RemoteSshExecutor, options: RemoteInstallOptions): Promise<RemoteInstallResult> {
  return installRemoteBeam(ssh, options)
}
