import { describe, expect, it } from 'vitest'

import { SECTIONS } from './constants'
import { SETTINGS_NAV_SECTIONS } from './nav-sections'

describe('settings nav taxonomy', () => {
  it('keeps Billing out of the navigation list', () => {
    expect(SETTINGS_NAV_SECTIONS.flatMap(section => section.views)).not.toContain('billing')
  })

  it('files every config section under exactly one category', () => {
    const views = SETTINGS_NAV_SECTIONS.flatMap(section => section.views)

    for (const section of SECTIONS) {
      expect(views.filter(view => view === `config:${section.id}`)).toHaveLength(1)
    }
  })

  it('gives every category a heading and at least one view', () => {
    for (const section of SETTINGS_NAV_SECTIONS) {
      expect(section.labelKey).toBeTruthy()
      expect(section.views.length).toBeGreaterThan(0)
    }
  })
})
