import { describe, expect, it } from 'vitest'

import { normalizeGatewaySettingsState } from './gateway-settings'

describe('normalizeGatewaySettingsState', () => {
  it('fills missing and undefined persisted fields with canonical defaults', () => {
    const normalized = normalizeGatewaySettingsState({
      mode: 'ssh',
      sshHost: 'box.example',
      sshUser: undefined
    })

    expect(normalized.mode).toBe('ssh')
    expect(normalized.sshHost).toBe('box.example')
    expect(normalized.sshUser).toBe('')
    expect(normalized.sshPort).toBeNull()
  })

  it('coerces retired remote/cloud modes to local', () => {
    const normalized = normalizeGatewaySettingsState({
      mode: 'cloud' as unknown as 'local'
    })

    expect(normalized.mode).toBe('local')
  })

  it('returns an independent default state for invalid persisted data', () => {
    const first = normalizeGatewaySettingsState(null)
    const second = normalizeGatewaySettingsState(undefined)

    expect(first).toEqual(second)
    expect(first).not.toBe(second)
  })
})
