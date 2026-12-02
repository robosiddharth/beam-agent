// Preload for the Office Pack's `<webview>` guests. main.ts installs this
// file via `will-attach-webview` on the `persist:office-pack` partition only
// (see installOfficeGuestPreload), so no other webview inherits it.
//
// The editors read their settings from localStorage at boot; this preload
// seeds the keys the user set in Beam > Settings > Beam Space BEFORE the
// editors' first script runs, so language and look apply from the first
// paint and the guest never needs a network or a host API to honor them.
//
// The guest runs with contextIsolation, so this preload shares the guest's
// DOM and storage but never its JavaScript world — it writes localStorage
// and exposes nothing else.

import { applyOfficeGuestSeed, type GuestSeedPair } from './office-guest-preload'

const { contextBridge, ipcRenderer } = require('electron') as {
  contextBridge?: { exposeInMainWorld(key: string, api: unknown): void }
  ipcRenderer: {
    sendSync(channel: string): GuestSeedPair[] | null | undefined
    invoke(channel: string, ...args: unknown[]): Promise<unknown>
  }
}

// Expose audited openExternal bridge for guest webviews
try {
  if (contextBridge && typeof contextBridge.exposeInMainWorld === 'function') {
    contextBridge.exposeInMainWorld('beamOfficeBridge', {
      openExternal: (url: string) => {
        if (typeof url === 'string') {
          return ipcRenderer.invoke('beam:office-pack:openExternal', url).catch(() => {})
        }
      }
    })
  }
} catch {
  // guest without context bridge
}

// The seed must arrive synchronously: the preload cannot await anything
// without racing the page's own scripts.
const seed = ipcRenderer.sendSync('beam:office-pack-settings:guest-seed')

if (Array.isArray(seed) && seed.length > 0) {
  applyOfficeGuestSeed(seed, window.localStorage)
}
