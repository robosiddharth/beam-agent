import { atom } from 'nanostores'

import { updateComputerUseSettings } from '@/api/toolsets'
import { canUseHud, openHud } from '@/store/hud'
import { isMainWindow } from '@/store/windows'

/**
 * HUD auto-open configuration and dispatch for desktop automation.
 *
 * User approved exception to "offer, don't hijack":
 * Automatically front/open the floating HUD when computer_use tool starts,
 * allowing the user to observe actions real-time while remaining click-through
 * and invisible to vision captures (via setContentProtection(true)).
 */

export const $hudAutoOpen = atom<boolean>(true)

export function hudAutoOpenEnabled(): boolean {
  return $hudAutoOpen.get()
}

export function setHudAutoOpen(enabled: boolean): void {
  $hudAutoOpen.set(enabled)
  void updateComputerUseSettings({ hud_auto_open: enabled }).catch(err => {
    console.error('Failed to persist computer_use.hud_auto_open:', err)
  })
}

export function syncHudAutoOpen(enabled: boolean): void {
  $hudAutoOpen.set(enabled)
}

/**
 * Triggered on incoming live gateway events.
 * If tool.start is for computer_use, auto-open HUD when enabled.
 */
export function handleHudAutoOpenOnToolStart(event: {
  type: string
  replayed?: boolean
  payload?: unknown
}): void {
  if (event.replayed || event.type !== 'tool.start') {
    return
  }

  if (!hudAutoOpenEnabled() || !isMainWindow() || !canUseHud()) {
    return
  }

  const payload = event.payload as { name?: string; tool_id?: string } | undefined
  const toolName = payload?.name || payload?.tool_id || ''

  if (toolName === 'computer_use' || toolName.startsWith('computer_use')) {
    openHud()
  }
}
