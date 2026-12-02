import { setAccentOverride } from './accent-override'
import { normalizeHex } from './color'
import { beamDarkTheme } from './presets'
import { requestTheme } from './request'
import { retintTheme } from './retint'
import { installUserTheme } from './user-themes'

/**
 * Save an accent as the live profile's theme: a Beam copy retinted to `accent`, installed as a user
 * theme. `null` or the brand blue returns to the built-in Beam theme. Clears the unsaved
 * `$accentOverride` preview. An unparseable colour changes nothing.
 */
export function persistAccent(accent: null | string): void {
  const hex = accent === null ? null : normalizeHex(accent)

  if (accent !== null && !hex) {
    return
  }

  const theme =
    hex === null || hex === normalizeHex(beamDarkTheme.colors.primary)
      ? beamDarkTheme
      : installUserTheme({
          ...retintTheme(beamDarkTheme, hex),
          name: `beam-accent-${hex.slice(1)}`,
          label: `${beamDarkTheme.label} (${hex})`
        })

  requestTheme(theme.name)
  setAccentOverride(null)
}
