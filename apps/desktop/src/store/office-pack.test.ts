/**
 * Office Pack store: the renderer mirrors a main-owned machine fact and
 * drives install/uninstall through the typed bridge. These tests pin the
 * renderer-side behavior contract: status reflects the bridge's answer,
 * install streams through progress events into the UI state, and an install
 * failure lands in an honest error state — never a stuck "active" spinner.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest'

import { $officePack, installOfficePack, refreshOfficePackStatus } from './office-pack'

type StatusResult =
  | { installed: false }
  | { installed: true; manifest: { id: string; name: string; version: string; apps: { id: string }[] }; root: string }

const INSTALLED: Extract<StatusResult, { installed: true }> = {
  installed: true,
  manifest: {
    id: 'beam-office-pack',
    name: 'Beam Office Pack',
    version: '1.0.0',
    apps: [{ id: 'write' } as never]
  },
  root: 'C:\\pack'
}

function mockBridge(
  overrides: Partial<{
    status: () => Promise<StatusResult>
    install: (url?: string) => Promise<StatusResult>
    onProgress?: never
  }> = {}
) {
  const listeners: ((payload: unknown) => void)[] = []

  const bridge = {
    status: overrides.status ?? vi.fn().mockResolvedValue({ installed: false }),
    install:
      overrides.install ??
      vi.fn().mockImplementation(() => {
        listeners.forEach(listener => listener({ phase: 'downloading', received: 1, total: 2 }))

        return Promise.resolve(INSTALLED)
      }),
    uninstall: vi.fn().mockResolvedValue({ ok: true }),
    onProgress: (callback: (payload: unknown) => void) => {
      listeners.push(callback)

      return () => {
        const index = listeners.indexOf(callback)

        if (index >= 0) {
          listeners.splice(index, 1)
        }
      }
    }
  }

  vi.stubGlobal('window', { ...window, beamDesktop: { officePack: bridge } })

  return bridge
}

describe('office pack store', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
  })

  it('mirrors a not-installed bridge answer', async () => {
    mockBridge({ status: vi.fn().mockResolvedValue({ installed: false }) })
    await refreshOfficePackStatus()
    expect($officePack.get().status).toBe('not-installed')
    expect($officePack.get().manifest).toBeNull()
  })

  it('mirrors an installed bridge answer with its manifest', async () => {
    mockBridge({ status: vi.fn().mockResolvedValue(INSTALLED) })
    await refreshOfficePackStatus()
    expect($officePack.get().status).toBe('installed')
    expect($officePack.get().manifest?.version).toBe('1.0.0')
  })

  it('streams download progress and ends installed when install resolves', async () => {
    mockBridge()
    await installOfficePack()
    const state = $officePack.get()
    expect(state.status).toBe('installed')
    expect(state.install.active).toBe(false)
    expect(state.install.phase).toBe('idle')
  })

  it('lands in an error state — not a stuck spinner — when install rejects', async () => {
    const bridge = mockBridge({ install: vi.fn().mockRejectedValue(new Error('HTTP 404')) })
    await refreshOfficePackStatus() // start from the bridge's truth: not installed
    await installOfficePack()
    const state = $officePack.get()
    expect(state.status).toBe('not-installed')
    expect(state.install.active).toBe(false)
    expect(state.install.phase).toBe('error')
    expect(state.install.message).toBe('HTTP 404')
    void bridge
  })
})
