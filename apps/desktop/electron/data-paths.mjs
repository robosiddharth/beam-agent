// data-paths.mjs — the pure path-resolution core, shared by the desktop app
// (via data-paths.ts, a typed re-export) and the CI smoke driver (which runs
// under Node's type-stripping and therefore cannot import the app's
// extensionless TypeScript directly). No Electron imports here; only node:path.
//
// data-paths.ts re-exports these names and adds the TypeScript-facing
// `BeamHomeOptions` interface. Keep the two in lockstep: every behavior in
// this file is exercised by data-paths.test.ts through the re-export.

import path from 'node:path'

/** A BEAM_HOME rooted inside a `profiles/` directory names the profile's
 * parent (the home), not the profile directory itself. */
function normalizeBeamHomeRoot(beamHome, pathModule) {
  if (!beamHome) {
    return beamHome
  }
  const resolved = pathModule.resolve(String(beamHome))
  const parent = pathModule.dirname(resolved)
  if (pathModule.basename(parent).toLowerCase() === 'profiles') {
    return pathModule.dirname(parent)
  }
  return resolved
}

/**
 * The platform default Beam home, matching Python's
 * `beam_constants._get_platform_default_beam_home()`:
 * `<LOCALAPPDATA>/beam` on Windows (or `~/.beam` when LOCALAPPDATA is
 * missing) and `~/.beam` everywhere else, plus the literal
 * `BEAM_DATA_DIR_SUFFIX` used by isolated test/bundle homes.
 */
export function platformDefaultBeamHome(home, env = process.env, platform = process.platform) {
  const suffix = env.BEAM_DATA_DIR_SUFFIX || ''
  if (platform === 'win32') {
    const base = (env.LOCALAPPDATA || '').trim() || path.win32.join(home, 'AppData', 'Local')
    return path.win32.join(base, 'beam') + suffix
  }
  return path.posix.join(home, '.beam') + suffix
}

/**
 * The explicit Electron userData override, if any. A bundle bakes the canonical
 * `BEAM_DESKTOP_USER_DATA_DIR` (scripts/releases/bundle_env.py), while a dev
 * harness or a pre-rename bundle still exports the `BEAM_DESKTOP_USER_DATA_DIR`
 * spelling; both name the same override, and the canonical one wins when a bake
 * and a stale ambient value are both present.
 */
export function desktopUserDataOverride(env = process.env) {
  return env.BEAM_DESKTOP_USER_DATA_DIR || env.BEAM_DESKTOP_USER_DATA_DIR
}

export function resolveDesktopUserData(defaultPath, env = process.env) {
  const override = desktopUserDataOverride(env)
  return override ? path.resolve(override) : defaultPath + (env.BEAM_DATA_DIR_SUFFIX || '')
}

/**
 * Resolve the one authoritative Beam home for this process.
 *
 * `BEAM_HOME` is the only environment override; there is deliberately no
 * `BEAM_HOME` fallback, because the backend reads `BEAM_HOME` only and a
 * split between the two would scatter config/sessions/logs.
 */
export function resolveDesktopBeamHome({
  home,
  env = process.env,
  platform = process.platform,
  directoryExists = () => false,
  readWindowsHome = () => null
}) {
  const paths = platform === 'win32' ? path.win32 : path.posix
  if (env.BEAM_HOME) {
    return normalizeBeamHomeRoot(env.BEAM_HOME, paths)
  }
  // Fresh-install rehearsals must not touch the real Beam home.
  const userDataOverride = desktopUserDataOverride(env)
  if (userDataOverride) {
    return paths.join(paths.resolve(userDataOverride), 'beam-home')
  }
  if (platform === 'win32' && env.BEAM_HOME === undefined) {
    // Explorer can miss setx changes. An explicit empty value opts out of that fallback.
    const registryHome = readWindowsHome()
    if (registryHome) {
      return normalizeBeamHomeRoot(registryHome, paths)
    }
  }
  const defaultHome = platformDefaultBeamHome(home, env, platform)
  // One-time migration for installs created before the Beam rename: keep the
  // user's existing config/sessions rather than starting from an empty home.
  // This is a directory migration, never an environment-variable fallback.
  if (!env.BEAM_DATA_DIR_SUFFIX) {
    const legacy = paths.join(home, '.hermes')
    if (!directoryExists(defaultHome) && legacy !== defaultHome && directoryExists(legacy)) {
      return legacy
    }
  }
  return defaultHome
}
