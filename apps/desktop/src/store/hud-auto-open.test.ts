import { beforeEach, describe, expect, it, vi } from 'vitest'

import * as toolsetsApi from '@/api/toolsets'

import * as hudModule from './hud'
import { $hudAutoOpen, handleHudAutoOpenOnToolStart, hudAutoOpenEnabled, setHudAutoOpen } from './hud-auto-open'
import * as windowsModule from './windows'

vi.mock('@/api/toolsets', () => ({
  updateComputerUseSettings: vi.fn().mockResolvedValue({ ok: true, settings: {} })
}))

describe('HUD auto-open store & gateway event handler', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    $hudAutoOpen.set(true)
    vi.spyOn(windowsModule, 'isMainWindow').mockReturnValue(true)
    vi.spyOn(hudModule, 'canUseHud').mockReturnValue(true)
    vi.spyOn(hudModule, 'openHud').mockImplementation(() => {})
  })

  it('defaults to true (user-approved exception)', () => {
    expect(hudAutoOpenEnabled()).toBe(true)
  })

  it('updates state and persists via updateComputerUseSettings on setHudAutoOpen', () => {
    setHudAutoOpen(false)
    expect(hudAutoOpenEnabled()).toBe(false)
    expect(toolsetsApi.updateComputerUseSettings).toHaveBeenCalledWith({ hud_auto_open: false })
  })

  it('calls openHud when live computer_use tool starts and auto-open is enabled', () => {
    handleHudAutoOpenOnToolStart({
      type: 'tool.start',
      replayed: false,
      payload: { name: 'computer_use', tool_id: 'tool_123' }
    })
    expect(hudModule.openHud).toHaveBeenCalledTimes(1)
  })

  it('does NOT call openHud when event is replayed', () => {
    handleHudAutoOpenOnToolStart({
      type: 'tool.start',
      replayed: true,
      payload: { name: 'computer_use' }
    })
    expect(hudModule.openHud).not.toHaveBeenCalled()
  })

  it('does NOT call openHud when auto-open is disabled', () => {
    $hudAutoOpen.set(false)
    handleHudAutoOpenOnToolStart({
      type: 'tool.start',
      replayed: false,
      payload: { name: 'computer_use' }
    })
    expect(hudModule.openHud).not.toHaveBeenCalled()
  })

  it('does NOT call openHud for other tools (e.g. bash, edit)', () => {
    handleHudAutoOpenOnToolStart({
      type: 'tool.start',
      replayed: false,
      payload: { name: 'bash' }
    })
    expect(hudModule.openHud).not.toHaveBeenCalled()
  })

  it('does NOT call openHud when not in main window', () => {
    vi.spyOn(windowsModule, 'isMainWindow').mockReturnValue(false)
    handleHudAutoOpenOnToolStart({
      type: 'tool.start',
      replayed: false,
      payload: { name: 'computer_use' }
    })
    expect(hudModule.openHud).not.toHaveBeenCalled()
  })
})
