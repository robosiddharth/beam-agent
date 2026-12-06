import { useStore } from '@nanostores/react'
import { useCallback, useEffect, useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle
} from '@/components/ui/dialog'
import { Progress } from '@/components/ui/progress'
import { triggerHaptic } from '@/lib/haptics'
import { CheckCircle2, Cloud, Download, Loader2, Mic, Package, Play, ShieldLock, X } from '@/lib/icons'
import { cn } from '@/lib/utils'
import { watchOnlineFreeNetwork } from '@/lib/voice-network-guard'
import {
  cancelVoicePackDownload,
  downloadSpeedMbps,
  fetchVoicePacks,
  fetchVoicePreview,
  formatBytes,
  formatDownloadSpeed,
  selectVoicePack,
  startVoicePackDownload,
  subscribeVoicePackProgress,
  VOICE_PACK_PREVIEW_TEXT,
  type VoicePackId,
  type VoicePackProgressEvent,
  type VoicePackStatus
} from '@/lib/voice-packs'
import { notifyError } from '@/store/notifications'
import { $activeVoicePack, $voicePacks, $voicePackSetupOpen, closeVoicePackSetup } from '@/store/voice-packs'

import { Pill } from './primitives'

const PACK_COPY: Record<VoicePackId, { badge: string; body: string; icon: typeof Cloud; title: string }> = {
  'beam-pack': {
    title: 'Beam Pack',
    body: 'Flagship full-duplex conversational voice pack with sub-400ms turn latency, WebRTC AEC3, neural denoising, streaming STT, and clause-chunked TTS under 1GB RAM.',
    badge: '< 1 GB RAM · Full Duplex · Sub-400ms',
    icon: ShieldLock
  },
  'online-free': {
    title: 'Free Online (Recommended for Instant Use)',
    body: 'No download needed. Uses high-quality Microsoft Neural & Windows voices. Works immediately.',
    badge: 'Zero Setup · High Quality',
    icon: Cloud
  },
  'offline-lightweight': {
    title: 'Offline Lightweight Pack (Kokoro + SenseVoice)',
    body: '100% offline & private. Low RAM usage (<1 GB). Natural Kokoro voice + emotion-detecting STT.',
    badge: '360 MB Download · Low-end PC Friendly',
    icon: Package
  },
  'offline-studio': {
    title: 'Offline Studio Pack (Kokoro v1.0 + Whisper Turbo)',
    body: 'Maximum Kokoro quality + Whisper Turbo STT accuracy. Recommended for 8GB+ RAM systems.',
    badge: '1.3 GB Download · Studio Grade (<4GB RAM)',
    icon: ShieldLock
  }
}

const PACK_ORDER: VoicePackId[] = ['beam-pack', 'online-free', 'offline-lightweight', 'offline-studio']

function packById(packs: VoicePackStatus[], id: string): VoicePackStatus | undefined {
  return packs.find(pack => pack.pack_id === id)
}

/** Play one preview line for a card: instant OS voices online, engine audio offline. */
async function previewPack(packId: VoicePackId, installed: boolean): Promise<boolean> {
  if (packId === 'online-free' || installed) {
    const dataUrl = await fetchVoicePreview().catch(() => null)

    if (dataUrl) {
      await new Audio(dataUrl).play()

      return true
    }
  }

  if (packId === 'online-free' && typeof window !== 'undefined' && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel()
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(VOICE_PACK_PREVIEW_TEXT))

    return true
  }

  return false
}

/**
 * First-run / "Change Voice Engine" voice setup. Three cards: Free Online
 * (instant) and the two offline downloads with live `audio:voice-pack-progress`
 * bars, speed readout, cancel, and a Test Voice preview per card.
 */
export function VoicePackModal() {
  const open = useStore($voicePackSetupOpen)
  const activePack = useStore($activeVoicePack)
  const packs = useStore($voicePacks)
  const [busy, setBusy] = useState<string | null>(null)
  const [events, setEvents] = useState<Record<string, VoicePackProgressEvent>>({})
  const [speed, setSpeed] = useState<string>('')
  // The local `busy` ref mirrors busy state for async handlers.
  const busyRef = useRef<string | null>(null)

  const refresh = useCallback(async () => {
    const response = await fetchVoicePacks().catch(() => null)

    if (response) {
      $voicePacks.set(response.packs)
      $activeVoicePack.set((response.active_pack as VoicePackId) || 'online-free')
    }
  }, [])

  // Network resilience: when connectivity drops in Free Online Mode, prompt
  // to switch to an offline pack or Windows SAPI (lifetime of the app).
  useEffect(() => watchOnlineFreeNetwork(), [])

  // Load once on open + subscribe to live progress events while visible.
  useEffect(() => {
    if (!open) {
      return
    }

    void refresh()

    let unsubscribe: (() => void) | null = null
    let cancelled = false
    // Download-speed tracker (closure scope, not a mirrored ref).
    let prevSample = { at: 0, bytes: 0 }

    void subscribeVoicePackProgress(null, event => {
      if (cancelled) {
        return
      }

      setEvents(previous => ({ ...previous, [event.pack_id]: event }))
      const now = Date.now()
      const delta = event.downloaded_bytes - prevSample.bytes

      if (prevSample.at === 0) {
        prevSample = { at: now, bytes: event.downloaded_bytes }
      } else {
        const mbps = downloadSpeedMbps(now - prevSample.at, delta)

        if (mbps !== null && now - prevSample.at > 250) {
          setSpeed(formatDownloadSpeed(mbps))
          prevSample = { at: now, bytes: event.downloaded_bytes }
        }
      }
    }).then(stop => {
      unsubscribe = stop
    })

    // Poll as a fallback for runtimes without the events channel.
    const poll = window.setInterval(() => void refresh(), 2000)

    return () => {
      cancelled = true
      window.clearInterval(poll)
      unsubscribe?.()
    }
  }, [open, refresh])

  const runBusy = async (key: string, work: () => Promise<void>) => {
    if (busyRef.current) {
      return
    }

    busyRef.current = key
    setBusy(key)

    try {
      await work()
      await refresh()
    } finally {
      busyRef.current = null
      setBusy(null)
    }
  }

  const onUse = (packId: VoicePackId) => {
    const row = packById(packs, packId)
    const installed = packId === 'online-free' || Boolean(row?.installed)

    if (!installed) {
      void runBusy(`${packId}:download`, async () => {
        await startVoicePackDownload(packId)
      })

      return
    }

    void runBusy(`${packId}:select`, async () => {
      await selectVoicePack(packId)
      triggerHaptic('open')
    })
  }

  const onCancel = (packId: VoicePackId) => {
    void runBusy(`${packId}:cancel`, async () => {
      await cancelVoicePackDownload(packId)
    })
  }

  const onPreview = (packId: VoicePackId) => {
    const row = packById(packs, packId)
    const installed = packId === 'online-free' || Boolean(row?.installed)
    void previewPack(packId, installed)
      .then(played => {
        if (!played) {
          notifyError(new Error('Download this pack to preview its voice'), 'Voice preview')
        }
      })
      .catch(error => {
        notifyError(error, 'Voice preview')
      })
  }

  return (
    <Dialog onOpenChange={next => !next && closeVoicePackSetup()} open={open}>
      <DialogContent className="max-h-[85vh] max-w-lg overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Choose your voice engine</DialogTitle>
          <DialogDescription>
            Start free right away, or download a private offline pack. You can switch engines any time in Settings →
            Voice.
          </DialogDescription>
        </DialogHeader>

        <div className="grid gap-2">
          {PACK_ORDER.map(packId => {
            const copy = PACK_COPY[packId]
            const row = packById(packs, packId)
            const installed = packId === 'online-free' || Boolean(row?.complete)
            const isActive = activePack === packId
            const event = events[packId]
            const downloading = Boolean(row?.downloading) || event?.status === 'downloading'
            const percent = event?.percent ?? row?.progress?.percent ?? 0
            const progressValue = Math.min(1, Math.max(0, percent / 100))
            const isBusy = busy === `${packId}:download` || busy === `${packId}:select` || busy === `${packId}:cancel`
            const Icon = copy.icon

            return (
              <div
                className={cn(
                  'rounded-lg border p-3 transition-colors',
                  isActive ? 'border-primary bg-background' : 'border-border bg-card'
                )}
                key={packId}
              >
                <div className="flex items-start gap-2.5">
                  <Icon className="mt-0.5 size-5 shrink-0 text-muted-foreground" />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-sm font-medium">{copy.title}</span>
                      <Pill tone={isActive ? 'success' : 'muted'}>{isActive ? 'Active' : copy.badge}</Pill>
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">{copy.body}</p>
                    {row && row.size_bytes > 0 && (
                      <p className="mt-1 text-[11px] text-muted-foreground">{formatBytes(row.size_bytes)} on disk</p>
                    )}
                  </div>
                </div>

                {downloading && (
                  <div className="mt-2.5 grid gap-1.5">
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>
                        {Math.round(percent)}%{speed && event?.status === 'downloading' ? ` · ${speed}` : ''}
                      </span>
                      <span className="truncate">{event?.file || row?.progress?.current_file || ''}</span>
                    </div>
                    <Progress value={progressValue} />
                    {event?.error && <p className="text-xs text-destructive">{event.error}</p>}
                  </div>
                )}

                <div className="mt-2.5 flex items-center gap-1.5">
                  <Button
                    disabled={isActive || isBusy}
                    onClick={() => onUse(packId)}
                    size="sm"
                    variant={isActive ? 'secondary' : 'default'}
                  >
                    {isBusy ? (
                      <Loader2 className="animate-spin" />
                    ) : isActive ? (
                      <CheckCircle2 />
                    ) : installed ? (
                      <Mic />
                    ) : (
                      <Download />
                    )}
                    {isActive
                      ? 'Current engine'
                      : downloading
                        ? 'Downloading…'
                        : installed
                          ? 'Use this engine'
                          : 'Download & use'}
                  </Button>
                  {downloading && (
                    <Button disabled={isBusy} onClick={() => onCancel(packId)} size="sm" variant="outline">
                      <X />
                      Cancel
                    </Button>
                  )}
                  <Button onClick={() => onPreview(packId)} size="sm" variant="ghost">
                    <Play />
                    Test Voice
                  </Button>
                </div>
              </div>
            )
          })}
        </div>

        <DialogFooter>
          <Button onClick={closeVoicePackSetup} size="sm" variant="ghost">
            Maybe later
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
