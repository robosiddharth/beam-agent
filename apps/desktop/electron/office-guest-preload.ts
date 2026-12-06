// Logic half of the Office Pack guest preload; the wiring half lives in
// `office-guest-preload-entry.ts` (the bundled preload itself). This split
// keeps the seed rules unit-testable in a plain Node environment, the same
// way preview-guest-preload.ts does.
//
// The seed writes Beam Space settings into the guest's localStorage BEFORE
// the editors' scripts run, so language/look apply from the first paint.
// Only keys the user explicitly set in Beam > Settings > Beam Space are
// seeded: a value the user changed inside an editor's own Tools > Options is
// never clobbered by Beam. Per-app option blobs (`quire.opts`, `ledger.opts`)
// are MERGED over what the guest already stored, preserving every key Beam
// does not own.

export interface GuestSeedPair {
  key: string
  value: string
}

/** The slice of settings the preload needs (mirrors OfficePackSettings in
 *  office-pack-settings.ts; a structural copy so this file stays Electron-free). */
export interface OfficeGuestSeedSettings {
  userName: string
  userInitials: string
  lang: string
  look: string
  defaultFont: string
  defaultFontSize: number
  spell: boolean
}

/** The localStorage keys Beam owns per app, and the opts-blob keys it may
 *  write into them. Only owned keys are ever touched. */
const APP_OPTS_KEYS = ['quire', 'ledger'] as const

const OWNED_OPTS: Record<(typeof APP_OPTS_KEYS)[number], (keyof OfficeGuestSeedSettings)[]> = {
  quire: ['userName', 'userInitials', 'spell'],
  ledger: ['userName', 'defaultFont', 'defaultFontSize']
}

/** Build the full seed: direct localStorage pairs for suite keys plus the
 *  per-app opts values Beam owns. Values the user left at "editor default"
 *  ('' / 0) contribute nothing. */
export function buildOfficeGuestSeed(settings: OfficeGuestSeedSettings): GuestSeedPair[] {
  const pairs: GuestSeedPair[] = []

  if (settings.look) {
    pairs.push({ key: 'vibeoffice.look', value: settings.look })
  }

  if (settings.lang) {
    pairs.push({ key: 'vibeoffice.lang', value: settings.lang })
  }

  for (const app of APP_OPTS_KEYS) {
    const owned: Record<string, unknown> = { v: 2 }
    let has = false

    for (const field of OWNED_OPTS[app]) {
      const value = settings[field]

      // Sentinels ('' / 0) mean "editor default" — and spell at its default
      // (on) is what the editors do anyway, so it contributes nothing.
      if (value === '' || value === 0 || (field === 'spell' && value === true)) {
        continue
      }
      owned[field] = value
      has = true
    }

    if (has) {
      pairs.push({ key: `${app}.opts`, value: JSON.stringify(owned) })
    }
  }

  return pairs
}

/** Merge Beam's owned opts keys OVER what the guest already stored, keeping
 *  every key Beam does not own. Non-object stored values are replaced. */
export function mergeOwnedOpts(existing: unknown, owned: Record<string, unknown>): Record<string, unknown> {
  const base =
    typeof existing === 'object' && existing !== null && !Array.isArray(existing)
      ? { ...(existing as Record<string, unknown>) }
      : {}

  return { ...base, ...owned }
}

/** The storage face the entry injects; `localStorage` in the real preload. */
export interface GuestStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
}

/** Apply the seed to a guest's storage. Per-app opts pairs are merged over
 *  the stored blob; suite keys are set directly. */
export function applyOfficeGuestSeed(seed: GuestSeedPair[], storage: GuestStorage): void {
  for (const pair of seed) {
    const app = pair.key.endsWith('.opts') ? pair.key.slice(0, -'.opts'.length) : null

    if (app && (APP_OPTS_KEYS as readonly string[]).includes(app)) {
      try {
        const owned = JSON.parse(pair.value) as Record<string, unknown>
        let existing: unknown = null

        try {
          existing = JSON.parse(storage.getItem(pair.key) ?? 'null')
        } catch {
          existing = null
        }

        storage.setItem(pair.key, JSON.stringify(mergeOwnedOpts(existing, owned)))
      } catch {
        // A malformed owned blob never breaks the guest's boot; the editor
        // falls back to its own defaults for that app.
      }

      continue
    }

    storage.setItem(pair.key, pair.value)
  }
}
