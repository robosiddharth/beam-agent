import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { $busy } from '@/store/session'

import { HudControlBar } from './hud-control-bar'

describe('HudControlBar', () => {
  beforeEach(() => {
    $busy.set(false)
  })

  afterEach(() => {
    $busy.set(false)
  })

  it('renders default idle state when agent is not busy', () => {
    render(<HudControlBar />)
    expect(screen.getByText('BEAM GHOST HUD')).toBeDefined()
    expect(screen.queryByText('STOP RUN')).toBeNull()
  })

  it('renders active state and action buttons when agent is busy', () => {
    $busy.set(true)
    const onAskQuestion = vi.fn()
    const onEmergencyStop = vi.fn()

    render(<HudControlBar onAskQuestion={onAskQuestion} onEmergencyStop={onEmergencyStop} />)

    expect(screen.getByText('BEAM COMPUTER USE ACTIVE')).toBeDefined()
    expect(screen.getByText('What are you doing?')).toBeDefined()
    expect(screen.getByText('Time remaining?')).toBeDefined()
    expect(screen.getByText('STOP RUN')).toBeDefined()

    // Test clicking What are you doing?
    fireEvent.click(screen.getByText('What are you doing?'))
    expect(onAskQuestion).toHaveBeenCalledWith('What are you doing right now?')

    // Test clicking STOP RUN
    fireEvent.click(screen.getByText('STOP RUN'))
    expect(onEmergencyStop).toHaveBeenCalled()
  })
})
