// Backend subcommand routing for the desktop-managed Beam process.
//
// The desktop app launches its own headless backend as
// `python -m beam_cli.main serve`.
// These helpers are pure so they can be unit-tested without Electron.

import { backendProfileArg } from './profile-id-guard'

/**
 * Build the canonical headless backend argv (always `serve`).
 *
 * The caller prefixes this with the interpreter (`-m beam_cli.main`) or hands
 * it to a launcher that already carries the module; see source-backend.ts and
 * windows-backend-path.ts.
 *
 * @param {string} [profile] optional Beam profile to pin via `--profile`.
 */
export function serveBackendArgs(profile?: string) {
  // A non-slug value (numeric roster id, display label) must never cross into
  // spawn argv: the CLI used to str()-coerce it into a phantom profiles/0 dir (#88842).
  const pinned = backendProfileArg(profile)
  const head = pinned ? ['--profile', pinned] : []

  return [...head, 'serve', '--host', '127.0.0.1', '--port', '0']
}
