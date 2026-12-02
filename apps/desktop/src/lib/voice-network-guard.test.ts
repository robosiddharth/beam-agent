import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { watchOnlineFreeNetwork } from './voice-network-guard'

interface RecordedNotification {
  kind: 'warning' | 'info'
  title: string
  message: string
  action?: { label: string; onClick: () => void }
  secondaryAction?: { label: string; onClick: () => void }
  id?: string
  durationMs?: number
}

function harness(activePack = 'online-free') {
  const notifications: RecordedNotification[] = []
  const opened = vi.fn()
  const usedSapi = vi.fn()

  return {
    opened,
    usedSapi,
    notifications,
    watch: () =>
      watchOnlineFreeNetwork({
        fetchPacks: async () => ({ active_pack: activePack }),
        notify: (input: RecordedNotification) => {
          notifications.push(input)
        },
        openSetup: () => opened(),
        useWindowsSapi: () => usedSapi()
      })
  }
}

describe('watchOnlineFreeNetwork', () => {
  let detach: (() => void) | null = null

  beforeEach(() => {
    detach = null
  })

  afterEach(() => {
    detach?.()
    detach = null
  })

  it('prompts to switch when the network drops in Free Online Mode', async () => {
    const h = harness()
    detach = h.watch()

    window.dispatchEvent(new Event('offline'))
    await new Promise(resolve => setTimeout(resolve, 0))

    expect(h.notifications).toHaveLength(1)
    expect(h.notifications[0].message).toContain('offline Voice Pack or Windows SAPI')

    // The two recovery actions work.
    h.notifications[0].action!.onClick()
    expect(h.opened).toHaveBeenCalled()

    h.notifications[0].secondaryAction!.onClick()
    expect(h.usedSapi).toHaveBeenCalled()
  })

  it('stays quiet when an offline pack is active', async () => {
    const h = harness('offline-lightweight')
    detach = h.watch()

    window.dispatchEvent(new Event('offline'))
    await new Promise(resolve => setTimeout(resolve, 0))

    expect(h.notifications).toHaveLength(0)
  })

  it('detaching removes the listeners', async () => {
    const h = harness()
    const stop = h.watch()
    stop()

    window.dispatchEvent(new Event('offline'))
    await new Promise(resolve => setTimeout(resolve, 0))

    expect(h.notifications).toHaveLength(0)
  })
})
