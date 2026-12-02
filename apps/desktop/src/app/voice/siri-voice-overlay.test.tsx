import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  $voiceOverlayState,
  closeVoiceOverlay,
  openVoiceOverlay,
  setVoiceOverlayLevel,
  setVoiceOverlayMuted,
  setVoiceOverlayStatus,
  setVoiceOverlayTranscripts,
  toggleVoiceOverlayMinimized
} from '@/store/voice-overlay'

import { SiriVoiceOverlay } from './siri-voice-overlay'

afterEach(() => {
  cleanup()
  closeVoiceOverlay()
})

beforeEach(() => {
  closeVoiceOverlay()
})

describe('SiriVoiceOverlay (Modern Siri / Apple Intelligence Voice GUI)', () => {
  it('renders nothing when closed', () => {
    const { container } = render(<SiriVoiceOverlay />)
    expect(container.firstChild).toBeNull()
  })

  it('renders the screen-edge iridescent glow and center fluid orb when open', () => {
    openVoiceOverlay({ status: 'listening', engineName: 'Beam Pack' })

    render(<SiriVoiceOverlay />)

    expect(screen.getByTestId('siri-voice-overlay')).toBeDefined()
    expect(screen.getByTestId('siri-screen-edge-glow')).toBeDefined()
    expect(screen.getByTestId('siri-voice-orb')).toBeDefined()
    expect(screen.getByText('Beam Pack')).toBeDefined()
    expect(screen.getByText('Listening...')).toBeDefined()
  })

  it('updates audio level as CSS property for GPU-accelerated wave animation', () => {
    act(() => {
      openVoiceOverlay({ status: 'listening', level: 0.75 })
    })

    const { rerender } = render(<SiriVoiceOverlay />)

    const overlay = screen.getByTestId('siri-voice-overlay')
    expect(overlay.style.getPropertyValue('--siri-audio-level')).toBe('0.750')

    act(() => {
      setVoiceOverlayLevel(0.42)
    })
    rerender(<SiriVoiceOverlay />)
    expect(overlay.style.getPropertyValue('--siri-audio-level')).toBe('0.420')
  })

  it('reflects pipeline states: listening, thinking, speaking, and interrupted', () => {
    act(() => {
      openVoiceOverlay({ status: 'listening' })
    })
    const { rerender } = render(<SiriVoiceOverlay />)
    expect(screen.getByText('Listening...')).toBeDefined()

    act(() => {
      setVoiceOverlayStatus('thinking')
    })
    rerender(<SiriVoiceOverlay />)
    expect(screen.getByText('Thinking...')).toBeDefined()

    act(() => {
      setVoiceOverlayStatus('speaking')
    })
    rerender(<SiriVoiceOverlay />)
    expect(screen.getByText('Speaking...')).toBeDefined()

    act(() => {
      setVoiceOverlayStatus('interrupted')
    })
    rerender(<SiriVoiceOverlay />)
    expect(screen.getByText('Interrupted')).toBeDefined()
  })

  it('renders live user speech and assistant transcript streaming HUD', () => {
    openVoiceOverlay({ status: 'speaking' })
    setVoiceOverlayTranscripts({
      user: 'What is the speed of light?',
      assistant: 'The speed of light in vacuum is approximately 299,792 kilometers per second.'
    })

    render(<SiriVoiceOverlay />)

    expect(screen.getByTestId('siri-transcript-stream')).toBeDefined()
    expect(screen.getByText('"What is the speed of light?"')).toBeDefined()
    expect(screen.getByText('The speed of light in vacuum is approximately 299,792 kilometers per second.')).toBeDefined()
  })

  it('handles mute toggle, interrupt, and close actions', () => {
    const handleToggleMute = vi.fn()
    const handleInterrupt = vi.fn()
    const handleEnd = vi.fn()

    openVoiceOverlay({
      status: 'speaking',
      muted: false,
      onToggleMute: handleToggleMute,
      onInterrupt: handleInterrupt,
      onEnd: handleEnd
    })

    render(<SiriVoiceOverlay />)

    // Click Mute button
    const muteBtn = screen.getByLabelText('Mute Mic')
    fireEvent.click(muteBtn)
    expect(handleToggleMute).toHaveBeenCalledTimes(1)

    // Click Interrupt button (barge-in sub-60ms)
    const interruptBtn = screen.getByLabelText('Interrupt Playback')
    fireEvent.click(interruptBtn)
    expect(handleInterrupt).toHaveBeenCalledTimes(1)

    // Click Done/End button
    const doneBtn = screen.getByLabelText('End Conversation')
    fireEvent.click(doneBtn)
    expect(handleEnd).toHaveBeenCalledTimes(1)
    expect($voiceOverlayState.get().open).toBe(false)
  })

  it('switches to compact floating widget when minimized and back to full on expand', () => {
    openVoiceOverlay({ status: 'listening', minimized: false })

    const { rerender } = render(<SiriVoiceOverlay />)
    expect(screen.getByTestId('siri-screen-edge-glow')).toBeDefined()

    // Minimize
    act(() => {
      toggleVoiceOverlayMinimized()
    })
    rerender(<SiriVoiceOverlay />)

    expect(screen.queryByTestId('siri-screen-edge-glow')).toBeNull()
    expect(screen.getByLabelText('Beam Voice Agent Minimized')).toBeDefined()

    // Expand
    const expandBtn = screen.getByLabelText('Expand')
    fireEvent.click(expandBtn)
    rerender(<SiriVoiceOverlay />)

    expect(screen.getByTestId('siri-screen-edge-glow')).toBeDefined()
  })
})
