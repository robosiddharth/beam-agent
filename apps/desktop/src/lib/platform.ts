/**
 * Platform detection for the renderer.
 *
 * The renderer has no `process.platform`, and several surfaces need to know
 * which OS they're on — keybind glyphs, terminal shortcuts, and glass. One
 * definition so they can't disagree.
 *
 * Win10 vs Win11 is not visible here (both report NT 10.0). The real glass
 * gate is `beamDesktop.glassSupported`, which main/preload compute from
 * `os.release()`.
 */

/** The real OS under Electron/Node. A bundler that polyfills `process` can
 *  report a placeholder like `browser`, so only the three platforms this app
 *  ships on are trusted; anything else falls through to the navigator shim. */
const knownOs = (): 'darwin' | 'linux' | 'win32' | '' => {
  const platform = typeof process !== 'undefined' ? process.platform : ''

  return platform === 'darwin' || platform === 'linux' || platform === 'win32' ? platform : ''
}

/** jsdom claims `MacIntel` by default, so this is a last resort, never the
 *  first answer — `process.platform` above is the real one in the app. */
const navigatorPlatform = (): string =>
  typeof navigator !== 'undefined' ? navigator.platform || navigator.userAgent || '' : ''

export const isMacPlatform = (): boolean => {
  const os = knownOs()

  return os ? os === 'darwin' : /mac/i.test(navigatorPlatform())
}

// Not `/win/i` — that matches the substring inside `darwin`, which is jsdom's
// default userAgent. Win32 / Windows NT are the real tokens.
export const isWindowsPlatform = (): boolean => {
  const os = knownOs()

  return os ? os === 'win32' : /win32|windows/i.test(navigatorPlatform())
}

export const isLinuxPlatform = (): boolean => {
  const os = knownOs()

  return os ? os === 'linux' : /linux/i.test(navigatorPlatform())
}
