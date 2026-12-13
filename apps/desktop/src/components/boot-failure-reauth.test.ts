import { describe, expect, it } from 'vitest'

import type { DesktopConnectionConfig } from '@/global'

import {
  deriveProviderShape,
  isRemoteConfig,
  isRemoteReauthError,
  isRemoteReauthFailure,
  shouldApplyPostBootProgressError,
  sshFailureMessage
} from './boot-failure-reauth'

function config(overrides: Partial<DesktopConnectionConfig> = {}): DesktopConnectionConfig {
  return {
    envOverride: false,
    mode: 'ssh',
    profile: null,
    remoteAuthMode: 'token',
    remoteOauthConnected: false,
    remoteTokenPreview: null,
    remoteTokenSet: false,
    remoteUrl: '',
    secureTokenStorage: true,
    remoteTokenPlainText: false,
    sshHost: 'remote-box',
    sshUser: '',
    sshPort: null,
    sshKeyPath: '',
    sshRemoteBeamPath: '',
    sshRemoteProfile: '',
    ...overrides
  }
}

describe('isRemoteConfig', () => {
  it('recognizes SSH with a host as remote recovery without treating it as OAuth reauth', () => {
    const ssh = config({ mode: 'ssh', sshHost: 'remote-box' })

    expect(isRemoteConfig(ssh)).toBe(true)
    expect(isRemoteReauthFailure(ssh, 'SSH authentication failed.')).toBe(false)
  })

  it('false for local, incomplete SSH, and nullish', () => {
    expect(isRemoteConfig(config({ mode: 'local' }))).toBe(false)
    expect(isRemoteConfig(config({ mode: 'ssh', sshHost: '' }))).toBe(false)
    expect(isRemoteConfig(null)).toBe(false)
  })
})

describe('isRemoteReauthFailure', () => {
  it('false for local and SSH gateways', () => {
    expect(isRemoteReauthFailure(config({ mode: 'local' }))).toBe(false)
    expect(isRemoteReauthFailure(config({ mode: 'ssh', sshHost: 'remote-box' }))).toBe(false)
    expect(isRemoteReauthFailure(null)).toBe(false)
    expect(isRemoteReauthFailure(undefined)).toBe(false)
  })
})

describe('isRemoteReauthError', () => {
  it('recognizes auth-shaped boot errors', () => {
    expect(isRemoteReauthError('Your remote gateway session has expired.')).toBe(true)
    expect(isRemoteReauthError('OAuth: please sign in')).toBe(true)
    expect(isRemoteReauthError('Reached the gateway over HTTP, but the app token is invalid.')).toBe(true)
  })

  it('ignores non-auth boot errors and nullish', () => {
    expect(isRemoteReauthError('Beam background process exited during startup.')).toBe(false)
    expect(isRemoteReauthError(null)).toBe(false)
  })
})

describe('shouldApplyPostBootProgressError', () => {
  it('applies only confirmed reauth after a healthy boot — not transient ticket blips', () => {
    expect(shouldApplyPostBootProgressError('Your remote gateway session has expired.')).toBe(true)
    expect(
      shouldApplyPostBootProgressError(
        'Could not reach the remote Beam gateway while refreshing its WebSocket ticket. Try reconnecting.'
      )
    ).toBe(false)
    expect(shouldApplyPostBootProgressError('Lost connection to the gateway')).toBe(false)
    expect(shouldApplyPostBootProgressError(null)).toBe(false)
  })
})

describe('sshFailureMessage', () => {
  it('localizes SSH failures without changing non-SSH errors', () => {
    const copy = { sshErrAuth: 'localized auth', sshErrUnknown: 'localized unknown' }
    const ssh = config({ mode: 'ssh', sshHost: 'box' })
    expect(sshFailureMessage(ssh, 'SSH authentication failed', copy)).toBe('localized auth')
    expect(sshFailureMessage(ssh, 'unexpected failure', copy)).toBe('localized unknown')
    expect(sshFailureMessage(config({ mode: 'local' }), 'raw local error', copy)).toBe('raw local error')
  })
})

describe('deriveProviderShape', () => {
  it('generic copy when there are no providers', () => {
    expect(deriveProviderShape([])).toEqual({ isPassword: false, providerLabel: 'your identity provider' })
    expect(deriveProviderShape(null)).toEqual({ isPassword: false, providerLabel: 'your identity provider' })
  })

  it('password shape when the sole provider supports password', () => {
    expect(
      deriveProviderShape([{ name: 'basic', displayName: 'Username & Password', supportsPassword: true }])
    ).toEqual({ isPassword: true, providerLabel: 'Username & Password' })
  })

  it('OAuth shape when the provider is a redirect IDP', () => {
    expect(deriveProviderShape([{ name: 'oidc', displayName: 'Company SSO', supportsPassword: false }])).toEqual({
      isPassword: false,
      providerLabel: 'Company SSO'
    })
  })

  it('mixed deployment keeps generic OAuth copy (not every provider is password)', () => {
    const shape = deriveProviderShape([
      { name: 'basic', displayName: 'Username & Password', supportsPassword: true },
      { name: 'oidc', displayName: 'Company SSO', supportsPassword: false }
    ])

    expect(shape.isPassword).toBe(false)
    expect(shape.providerLabel).toBe('Username & Password')
  })

  it('falls back to name when displayName is empty', () => {
    expect(deriveProviderShape([{ name: 'basic', displayName: '', supportsPassword: true }]).providerLabel).toBe(
      'basic'
    )
  })
})
