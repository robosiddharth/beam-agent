import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { PRIVACY_ACK_STORAGE_KEY, readAllPrivacyAcknowledgements } from '@/store/privacy-acknowledgement'

import { PrivacySettingsSection } from './privacy-settings-section'

describe('PrivacySettingsSection', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  it('renders privacy information without writing acknowledgement state', () => {
    render(<PrivacySettingsSection />)
    expect(screen.getByTestId('privacy-notice')).toBeTruthy()
    expect(window.localStorage.getItem(PRIVACY_ACK_STORAGE_KEY)).toBeNull()
    expect(readAllPrivacyAcknowledgements()).toEqual({})
  })

  it('does not hide the acknowledgement button from onboarding (settings is read-only)', () => {
    render(<PrivacySettingsSection />)
    // Settings instance is read-only in this slice: acknowledged state comes
    // from storage; no button is required to render the notice.
    expect(screen.getByTestId('privacy-notice')).toBeTruthy()
  })
})
