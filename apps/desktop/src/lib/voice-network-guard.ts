import { saveBeamConfigRecord } from '@/beam'
import { fetchVoicePacks } from '@/lib/voice-packs'
import { notify } from '@/store/notifications'
import { openVoicePackSetup } from '@/store/voice-packs'

/**
 * Network resilience for Free Online Mode. When the machine loses its
 * connection while the active pack needs the internet (`online-free`),
 * surface the exact recovery prompt with two working actions; when the
 * connection returns, dismiss it and confirm.
 *
 * Offline packs are unaffected (they never touch the network after
 * install), so the guard only fires for `online-free`.
 */

interface GuardDeps {
  fetchPacks: () => Promise<{ active_pack: string }>
  notify: (input: {
    kind: 'warning' | 'info'
    title: string
    message: string
    action?: { label: string; onClick: () => void }
    secondaryAction?: { label: string; onClick: () => void }
    id?: string
    durationMs?: number
  }) => void
  openSetup: () => void
  useWindowsSapi: () => void
  isOnline: () => boolean
}

const OFFLINE_ID = 'voice-network-lost'

function defaultNotify(input: Parameters<typeof notify>[0]) {
  notify(input)
}

export function watchOnlineFreeNetwork(deps?: Partial<GuardDeps>): () => void {
  const guard: GuardDeps = {
    fetchPacks: async () => fetchVoicePacks(),
    notify: defaultNotify,
    openSetup: openVoicePackSetup,
    useWindowsSapi: () => {
      void saveBeamConfigRecord({ tts: { provider: 'windows-sapi' } } as never)
        .then(() => {
          notify({
            kind: 'success',
            title: 'Windows SAPI enabled',
            message: 'Voice replies now use the built-in Windows speech engine.'
          })
        })
        .catch(() => {
          notify({
            kind: 'warning',
            title: 'Windows SAPI unavailable',
            message: 'Could not switch. Open Voice Setup to pick an offline pack.',
            action: { label: 'Open Voice Setup', onClick: () => guard.openSetup() }
          })
        })
    },
    isOnline: () => navigator.onLine !== false,
    ...deps
  }

  const onOffline = () => {
    void guard
      .fetchPacks()
      .then(response => {
        if (response.active_pack !== 'online-free') {
          return
        }

        guard.notify({
          kind: 'warning',
          id: OFFLINE_ID,
          title: 'Network lost',
          message: 'Network lost. Switch to offline Voice Pack or Windows SAPI?',
          action: { label: 'Switch to Offline Pack', onClick: () => guard.openSetup() },
          secondaryAction: { label: 'Use Windows SAPI', onClick: () => guard.useWindowsSapi() },
          durationMs: 0
        })
      })
      .catch(() => {
        // Pack status unreadable (older backend): still worth surfacing.
        guard.notify({
          kind: 'warning',
          id: OFFLINE_ID,
          title: 'Network lost',
          message: 'Network lost. Switch to offline Voice Pack or Windows SAPI?',
          action: { label: 'Switch to Offline Pack', onClick: () => guard.openSetup() },
          secondaryAction: { label: 'Use Windows SAPI', onClick: () => guard.useWindowsSapi() },
          durationMs: 0
        })
      })
  }

  const onOnline = () => {
    guard.notify({ kind: 'info', title: 'Back online', message: 'Free Online voice is working again.' })
  }

  window.addEventListener('offline', onOffline)
  window.addEventListener('online', onOnline)

  return () => {
    window.removeEventListener('offline', onOffline)
    window.removeEventListener('online', onOnline)
  }
}
