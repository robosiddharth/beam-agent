/**
 * Beam Space — renderer mirror of Electron-owned editor defaults.
 *
 * Main is authoritative (it owns office-pack-settings.json and the guest
 * preload reads it straight from there); this store caches the values for
 * the settings UI and writes patches through the typed bridge. Scope:
 * per-machine, pack-independent — it survives an Office Pack uninstall.
 */

import { atom, onMount } from 'nanostores'

import type { OfficePackSettings } from '../../electron/office-pack-settings'

export const $officePackSettings = atom<OfficePackSettings | null>(null)

export async function refreshOfficePackSettings(): Promise<void> {
  const bridge = window.beamDesktop?.officePackSettings

  if (!bridge) {
    $officePackSettings.set(null)

    return
  }

  $officePackSettings.set(await bridge.get())
}

/** Patch one or more fields; the store keeps the full returned settings. */
export async function saveOfficePackSettings(patch: Partial<OfficePackSettings>): Promise<void> {
  const bridge = window.beamDesktop?.officePackSettings

  if (!bridge) {
    return
  }

  $officePackSettings.set(await bridge.set(patch))
}

onMount($officePackSettings, () => {
  void refreshOfficePackSettings()
})
