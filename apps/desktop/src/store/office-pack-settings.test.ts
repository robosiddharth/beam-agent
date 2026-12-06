/**
 * Office Space store: the renderer mirrors main-owned settings through the
 * typed bridge. Pinned: a missing bridge reads as "no settings" (the UI
 * degrades honestly), a patch persists via main and the store adopts the
 * authoritative returned value, not the patch the renderer hoped for.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { OfficePackSettings } from '../../electron/office-pack-settings'

import { $officePackSettings, refreshOfficePackSettings, saveOfficePackSettings } from './office-pack-settings'

const SETTINGS: OfficePackSettings = {
  userName: 'Ada Lovelace',
  userInitials: 'AL',
  saveDir: 'C:\\docs',
  saveMode: 'default',
  lang: 'de',
  look: 'paper2016',
  defaultFont: 'Calibri',
  defaultFontSize: 11,
  spell: true
}

function bridge(
  overrides: Partial<{
    get: () => Promise<unknown>
    set: (patch: Partial<OfficePackSettings>) => Promise<OfficePackSettings>
  }> = {}
): unknown {
  const b = {
    get: overrides.get ?? vi.fn().mockResolvedValue(SETTINGS),
    set:
      overrides.set ??
      (vi
        .fn()
        .mockImplementation((patch: Partial<OfficePackSettings>) => Promise.resolve({ ...SETTINGS, ...patch })) as (
        patch: Partial<OfficePackSettings>
      ) => Promise<OfficePackSettings>),
    pickSaveDir: vi.fn().mockResolvedValue(null)
  }

  vi.stubGlobal('window', { ...window, beamDesktop: { officePackSettings: b } })

  return b
}

describe('office pack settings store', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    $officePackSettings.set(null)
  })

  it('mirrors the bridge answer', async () => {
    bridge()
    await refreshOfficePackSettings()
    expect($officePackSettings.get()?.userName).toBe('Ada Lovelace')
  })

  it('reads as null when the bridge is missing (no desktop shell)', async () => {
    await refreshOfficePackSettings()
    expect($officePackSettings.get()).toBeNull()
  })

  it('adopts the authoritative value main returns, not the patch', async () => {
    bridge({
      set: vi.fn().mockResolvedValue({ ...SETTINGS, userName: 'Grace Hopper', saveMode: 'ask' })
    })
    await refreshOfficePackSettings()
    await saveOfficePackSettings({ saveMode: 'ask' })
    const state = $officePackSettings.get()
    expect(state?.userName).toBe('Grace Hopper')
    expect(state?.saveMode).toBe('ask')
  })
})
