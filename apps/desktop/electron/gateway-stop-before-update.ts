/** Windows uninstall delegates fleet draining to the engine before deleting files. */

import { execFileSync, type ExecFileSyncOptionsWithStringEncoding } from 'node:child_process'
import fs from 'node:fs'

export interface StopGatewayBeforeUpdateDeps {
  /** Defaults to process.platform === 'win32'; injectable for tests. */
  isWindows?: boolean
  /** Defaults to fs.existsSync; injectable for tests. */
  existsSync?: (p: string) => boolean
  /** Defaults to execFileSync from node:child_process; injectable for tests. */
  execFileSync?: (command: string, args: string[], options: ExecFileSyncOptionsWithStringEncoding) => Buffer | string
  /** Observability hook for tests. */
  spy?: (command: string, args: string[]) => void
}

export const GATEWAY_STOP_TIMEOUT_MS = 20_000

/** Canonical `gateway stop --all` argv, with or without a module prefix. */
export const GATEWAY_STOP_ARGS: readonly string[] = ['gateway', 'stop', '--all']

/**
 * Best-effort all-profile drain for uninstall. The deletion lock gate follows.
 *
 * `beamCommand` is the venv interpreter (run with `moduleArgs` prefixing the
 * canonical argv) or a pre-rename console launcher (run with the canonical argv
 * alone). Beam ships no terminal CLI, so the interpreter form is the normal
 * path; the launcher form only meets installs the desktop has not migrated.
 */
export function stopGatewayBeforeUpdate(
  beamCommand: string,
  beamHome: string,
  deps: StopGatewayBeforeUpdateDeps = {},
  moduleArgs: readonly string[] = []
): boolean {
  return runGatewayLifecycleCommand(beamCommand, [...moduleArgs, ...GATEWAY_STOP_ARGS], beamHome, deps)
}

function runGatewayLifecycleCommand(
  beamCommand: string,
  args: string[],
  beamHome: string,
  deps: StopGatewayBeforeUpdateDeps
): boolean {
  const isWindows = deps.isWindows ?? process.platform === 'win32'

  if (!isWindows) {
    return false
  }

  const existsSync = deps.existsSync ?? fs.existsSync
  const exec = deps.execFileSync ?? execFileSync

  if (deps.spy) {
    deps.spy(beamCommand, args)
  }

  if (!existsSync(beamCommand)) {
    return false
  }

  try {
    exec(beamCommand, args, {
      timeout: GATEWAY_STOP_TIMEOUT_MS,
      windowsHide: true,
      stdio: 'ignore',
      encoding: 'utf8',
      // The child must drain the SAME home the desktop resolved (registry
      // override, data-dir suffix, migrated legacy home); without the pin it
      // falls back to Python's platform default.
      env: beamHome ? { ...process.env, BEAM_HOME: beamHome } : process.env
    })

    return true
  } catch {
    // Best-effort (see header comment).
    return false
  }
}
