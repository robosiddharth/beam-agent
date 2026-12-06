/**
 * Office guest preload seed: what lands in the editors' localStorage before
 * their scripts run. The contract being pinned:
 *
 * - only keys the user explicitly set are seeded ('' / 0 sentinels
 *   contribute nothing), so a value tuned inside an editor's own Tools >
 *   Options is never clobbered by Beam;
 * - per-app opts blobs are MERGED over what the guest stored — every key
 *   Beam does not own survives (the user's own editor-side opts);
 * - a corrupt stored blob is replaced, not merged, and a malformed owned
 *   blob never breaks the guest's boot.
 */

import { describe, expect, it } from 'vitest'

import { applyOfficeGuestSeed, buildOfficeGuestSeed, type GuestSeedPair, mergeOwnedOpts } from './office-guest-preload'

const FULL = {
  userName: 'Ada Lovelace',
  userInitials: 'AL',
  lang: 'de',
  look: 'paper2016',
  defaultFont: 'Calibri',
  defaultFontSize: 11,
  spell: false
}

function fakeStorage(initial: Record<string, string> = {}): {
  store: Record<string, string>
  getItem(key: string): string | null
  setItem(key: string, value: string): void
} {
  const store = { ...initial }

  return {
    store,
    getItem: key => store[key] ?? null,
    setItem: (key, value) => {
      store[key] = value
    }
  }
}

describe('buildOfficeGuestSeed', () => {
  it('seeds nothing when every value is at "editor default"', () => {
    expect(
      buildOfficeGuestSeed({
        userName: '',
        userInitials: '',
        lang: '',
        look: '',
        defaultFont: '',
        defaultFontSize: 0,
        spell: true
      })
    ).toEqual([])
  })

  it('seeds the suite keys the user chose', () => {
    const pairs = buildOfficeGuestSeed(FULL)

    expect(pairs).toContainEqual({ key: 'vibeoffice.look', value: 'paper2016' })
    expect(pairs).toContainEqual({ key: 'vibeoffice.lang', value: 'de' })
  })

  it('seeds per-app opts for the keys Beam owns', () => {
    const pairs = buildOfficeGuestSeed(FULL)
    const quire = JSON.parse(pairs.find(p => p.key === 'quire.opts')!.value) as Record<string, unknown>
    const ledger = JSON.parse(pairs.find(p => p.key === 'ledger.opts')!.value) as Record<string, unknown>

    expect(quire).toMatchObject({ v: 2, userName: 'Ada Lovelace', userInitials: 'AL', spell: false })
    expect(ledger).toMatchObject({ v: 2, userName: 'Ada Lovelace', defaultFont: 'Calibri', defaultFontSize: 11 })
    // Slides has no Beam-owned opts in v1.
    expect(pairs.some(p => p.key === 'lectern.opts')).toBe(false)
  })

  it('spell at its default contributes no opts pair', () => {
    const pairs = buildOfficeGuestSeed({
      ...FULL,
      spell: true,
      userName: '',
      userInitials: '',
      defaultFont: '',
      defaultFontSize: 0
    })

    expect(pairs.some(p => p.key === 'quire.opts')).toBe(false)
  })
})

describe('applyOfficeGuestSeed', () => {
  it("merges Beam-owned opts keys over the guest's stored blob", () => {
    const storage = fakeStorage({
      'quire.opts': JSON.stringify({ v: 2, unit: 'cm', statusBar: true, userName: 'Old Name' })
    })

    const seed: GuestSeedPair[] = buildOfficeGuestSeed(FULL)

    applyOfficeGuestSeed(seed, storage)

    const quire = JSON.parse(storage.store['quire.opts']!) as Record<string, unknown>
    // Beam's owned keys win…
    expect(quire.userName).toBe('Ada Lovelace')
    // …and the user's editor-side keys survive untouched.
    expect(quire.unit).toBe('cm')
    expect(quire.statusBar).toBe(true)
  })

  it('replaces a corrupt stored opts blob instead of crashing', () => {
    const storage = fakeStorage({ 'ledger.opts': '{not json' })

    expect(() => applyOfficeGuestSeed(buildOfficeGuestSeed(FULL), storage)).not.toThrow()

    const ledger = JSON.parse(storage.store['ledger.opts']!) as Record<string, unknown>
    expect(ledger.userName).toBe('Ada Lovelace')
  })

  it('sets suite keys directly', () => {
    const storage = fakeStorage()

    applyOfficeGuestSeed(buildOfficeGuestSeed(FULL), storage)

    expect(storage.store['vibeoffice.look']).toBe('paper2016')
    expect(storage.store['vibeoffice.lang']).toBe('de')
  })
})

describe('mergeOwnedOpts', () => {
  it('treats a non-object stored value as absent', () => {
    expect(mergeOwnedOpts('junk', { userName: 'A' })).toEqual({ userName: 'A' })
    expect(mergeOwnedOpts([1], { userName: 'A' })).toEqual({ userName: 'A' })
  })
})
