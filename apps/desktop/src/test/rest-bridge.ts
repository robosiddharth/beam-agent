import { vi } from 'vitest'

import type { BeamApiRequest } from '@/global'

/** Install a fake `window.beamDesktop.api`, the preload bridge every REST helper sends through. */
export function installRestBridge(answer: (request: BeamApiRequest) => object) {
  const api = vi.fn(async (request: BeamApiRequest) => answer(request))

  Object.defineProperty(window, 'beamDesktop', { configurable: true, value: { api } })

  return api
}
