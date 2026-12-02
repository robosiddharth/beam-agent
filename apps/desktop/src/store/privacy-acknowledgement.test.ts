import { beforeEach, describe, expect, it } from 'vitest'

import {
  acknowledgePrivacy,
  needsPrivacyAcknowledgement,
  PRIVACY_ACK_STORAGE_KEY,
  PRIVACY_DISCLOSURE_VERSION,
  readAllPrivacyAcknowledgements
} from './privacy-acknowledgement'

describe('privacy acknowledgement store', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  it('requires acknowledgement on first use per provider', () => {
    expect(needsPrivacyAcknowledgement('openai')).toBe(true)
    acknowledgePrivacy('OpenAI')
    expect(needsPrivacyAcknowledgement('openai')).toBe(false)
    expect(needsPrivacyAcknowledgement('OPENAI')).toBe(false)
  })

  it('does not reuse another provider acknowledgement', () => {
    acknowledgePrivacy('openai')
    expect(needsPrivacyAcknowledgement('anthropic')).toBe(true)
  })

  it('changed version requires renewed acknowledgement', () => {
    acknowledgePrivacy('openai', PRIVACY_DISCLOSURE_VERSION)
    expect(needsPrivacyAcknowledgement('openai', 'v2')).toBe(true)
    expect(needsPrivacyAcknowledgement('openai', PRIVACY_DISCLOSURE_VERSION)).toBe(false)
  })

  it('persists only slug and version, never content or credentials', () => {
    acknowledgePrivacy('openai')
    const raw = window.localStorage.getItem(PRIVACY_ACK_STORAGE_KEY)
    expect(raw).toContain('openai')
    expect(raw).not.toContain('sk-')
    expect(raw).not.toContain('prompt')
    expect(readAllPrivacyAcknowledgements()).toEqual({ openai: PRIVACY_DISCLOSURE_VERSION })
  })

  it('empty provider still requires disclosure', () => {
    expect(needsPrivacyAcknowledgement('')).toBe(true)
  })
})
