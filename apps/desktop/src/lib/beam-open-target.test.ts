import { describe, expect, it } from 'vitest'

import {
  normalizeBeamOpenString,
  pathFromBeamDeepLink,
  pathFromOpenDeepLink,
  resolveBeamOpenPath
} from './beam-open-target'

describe('normalizeBeamOpenString', () => {
  it('accepts hash-router paths and strips a leading hash', () => {
    expect(normalizeBeamOpenString('/index-network/intent/1')).toBe('/index-network/intent/1')
    expect(normalizeBeamOpenString('#/index-network/intent/1')).toBe('/index-network/intent/1')
  })

  it('maps plugin-scoped beam:// deep links to the same path', () => {
    expect(normalizeBeamOpenString('beam://index-network/intent/1')).toBe('/index-network/intent/1')
    expect(normalizeBeamOpenString('beam://index-network/intent/1?focus=true')).toBe(
      '/index-network/intent/1?focus=true'
    )
  })

  it('maps beam://open/… deep links by stripping the open host', () => {
    expect(normalizeBeamOpenString('beam://open/index-network/intent/1')).toBe('/index-network/intent/1')
    expect(normalizeBeamOpenString('beam://open/settings/plugins')).toBe('/settings/plugins')
  })

  it('rejects reserved beam kinds and unsafe paths', () => {
    expect(normalizeBeamOpenString('beam://blueprint/morning-brief')).toBeNull()
    expect(normalizeBeamOpenString('beam://plugin/install')).toBeNull()
    expect(normalizeBeamOpenString('https://example.com/x')).toBeNull()
    expect(normalizeBeamOpenString('/../etc/passwd')).toBeNull()
    expect(normalizeBeamOpenString('index-network')).toBeNull()
  })
})

describe('resolveBeamOpenPath', () => {
  it('merges structured path + params', () => {
    expect(resolveBeamOpenPath({ path: '/index-network/intent/1', params: { focus: 'true' } })).toBe(
      '/index-network/intent/1?focus=true'
    )
  })

  it('resolves href the same as a bare string', () => {
    expect(resolveBeamOpenPath({ href: 'beam://index-network/intent/1' })).toBe('/index-network/intent/1')
  })
})

describe('pathFromBeamDeepLink', () => {
  it('builds the navigate path from a plugin-scoped deep-link payload', () => {
    expect(pathFromBeamDeepLink('index-network', 'intent/1')).toBe('/index-network/intent/1')
  })

  it('builds the navigate path from beam://open/… payloads', () => {
    expect(pathFromOpenDeepLink('index-network/intent/1')).toBe('/index-network/intent/1')
    expect(pathFromBeamDeepLink('open', 'agent/42')).toBe('/agent/42')
  })

  it('ignores reserved kinds', () => {
    expect(pathFromBeamDeepLink('blueprint', 'morning-brief')).toBeNull()
    expect(pathFromBeamDeepLink('plugin', 'install')).toBeNull()
  })
})
