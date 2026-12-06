import { type OwnerScope, ownerScoped } from '@/api/client'
import { beamApi } from '@/beam'
import { resolveSiblingWsUrl } from '@/lib/sibling-ws-url'

/**
 * Voice model packs: Free Online vs the two offline downloads
 * (`tools/voice_pack_manager.py` + `GET/POST /api/audio/voice-packs*`).
 *
 * The gateway owns bytes and activation; this module only shells the HTTP
 * endpoints and folds the `audio:voice-pack-progress` WebSocket events into
 * plain progress values (percent, MB/s) the modal renders. Dictation and
 * playback themselves stay on their existing seams (voice-stream /
 * voice-playback); a pack switch only changes which backend engine answers.
 */

export type VoicePackId = 'beam-pack' | 'online-free' | 'offline-lightweight' | 'offline-studio'

export interface VoicePackProgress {
  status: string
  downloaded_bytes: number
  total_bytes: number
  percent: number
  current_file: string
  error: string
}

export interface VoicePackStatus {
  pack_id: string
  display_name: string
  description: string
  target_ram: string
  installed: boolean
  complete: boolean
  missing_files: string[]
  size_bytes: number
  total_bytes: number
  estimated_download_bytes: number
  estimated_ram_bytes: number
  active: boolean
  downloading: string | null
  progress: VoicePackProgress
}

export interface VoicePacksResponse {
  ok: boolean
  active_pack: string
  packs: VoicePackStatus[]
}

export type VoicePackProgressEvent = {
  type: 'audio:voice-pack-progress'
  pack_id: string
  status: string
  file: string
  downloaded_bytes: number
  total_bytes: number
  percent: number
  file_downloaded_bytes: number
  file_total_bytes: number
  error: string
}

export const VOICE_PACK_EVENT_CHANNEL = 'audio.voice-packs'
export const VOICE_PACK_PROGRESS_EVENT = 'audio:voice-pack-progress'

/** Curated voices per pack — mirrors the backend catalogs (Edge subset, Kokoro, Audio8). */
export const VOICE_CATALOG: Record<VoicePackId, readonly { id: string; label: string }[]> = {
  'beam-pack': [
    { id: 'af_bella', label: 'Bella (US · female · ultra-low latency)' },
    { id: 'af_sarah', label: 'Sarah (US · female · conversational)' },
    { id: 'am_adam', label: 'Adam (US · male · crisp)' },
    { id: 'am_michael', label: 'Michael (US · male · natural)' },
    { id: 'bf_emma', label: 'Emma (UK · female · clear)' },
    { id: 'zf_xiaoxiao', label: 'Xiaoxiao (Chinese · female)' }
  ],
  'online-free': [
    { id: 'en-US-AriaNeural', label: 'Aria (US · female)' },
    { id: 'en-US-JennyNeural', label: 'Jenny (US · female)' },
    { id: 'en-US-GuyNeural', label: 'Guy (US · male)' },
    { id: 'en-GB-SoniaNeural', label: 'Sonia (UK · female)' },
    { id: 'es-ES-AlvaroNeural', label: 'Álvaro (Spain · male)' },
    { id: 'fr-FR-DeniseNeural', label: 'Denise (France · female)' }
  ],
  'offline-lightweight': [
    { id: 'af_bella', label: 'Bella (US · female)' },
    { id: 'af_sarah', label: 'Sarah (US · female)' },
    { id: 'am_adam', label: 'Adam (US · male)' },
    { id: 'am_michael', label: 'Michael (US · male)' },
    { id: 'bf_emma', label: 'Emma (UK · female)' },
    { id: 'zf_xiaoxiao', label: 'Xiaoxiao (Chinese · female)' }
  ],
  'offline-studio': [
    { id: 'af_bella', label: 'Bella (US · female)' },
    { id: 'af_sarah', label: 'Sarah (US · female)' },
    { id: 'am_adam', label: 'Adam (US · male)' },
    { id: 'am_michael', label: 'Michael (US · male)' },
    { id: 'bf_emma', label: 'Emma (UK · female)' },
    { id: 'zf_xiaoxiao', label: 'Xiaoxiao (Chinese · female)' }
  ]
}

export const VOICE_PACK_PREVIEW_TEXT = 'Hi! This is a Beam voice preview.'

/** The backend endpoint for a pack id; null for unknown ids. */
export function voicePackEndpoint(packId: string): VoicePackId | null {
  return packId === 'beam-pack' ||
    packId === 'online-free' ||
    packId === 'offline-lightweight' ||
    packId === 'offline-studio'
    ? packId
    : null
}

function packPost(path: string, packId: string, owner?: OwnerScope): Promise<{ ok: boolean }> {
  return beamApi<{ ok: boolean }>({
    ...ownerScoped(owner),
    method: 'POST',
    path,
    body: JSON.stringify({ pack_id: packId })
  })
}

export async function fetchVoicePacks(owner?: OwnerScope): Promise<VoicePacksResponse> {
  return beamApi<VoicePacksResponse>({ ...ownerScoped(owner), path: '/api/audio/voice-packs' })
}

export function startVoicePackDownload(packId: string, owner?: OwnerScope): Promise<{ ok: boolean }> {
  return packPost('/api/audio/voice-packs/download', packId, owner)
}

export function cancelVoicePackDownload(packId: string, owner?: OwnerScope): Promise<{ ok: boolean }> {
  return packPost('/api/audio/voice-packs/cancel', packId, owner)
}

export async function selectVoicePack(
  packId: string,
  owner?: OwnerScope
): Promise<{ ok: boolean; active_pack: string; applied: Record<string, unknown> }> {
  return beamApi({
    ...ownerScoped(owner),
    method: 'POST',
    path: '/api/audio/voice-packs/select',
    body: JSON.stringify({ pack_id: packId })
  })
}

/** Synthesize one preview line with the ACTIVE backend engine; null on failure. */
export async function fetchVoicePreview(owner?: OwnerScope): Promise<string | null> {
  try {
    const response = await beamApi<{ ok: boolean; data_url: string }>({
      ...ownerScoped(owner),
      method: 'POST',
      path: '/api/audio/speak',
      body: JSON.stringify({ text: VOICE_PACK_PREVIEW_TEXT })
    })

    return response?.data_url ?? null
  } catch {
    return null
  }
}

/** MB/s from two progress snapshots (null when time is not measurable yet). */
export function downloadSpeedMbps(elapsedMs: number, downloadedDeltaBytes: number): number | null {
  if (!Number.isFinite(elapsedMs) || elapsedMs <= 0 || downloadedDeltaBytes <= 0) {
    return null
  }

  return downloadedDeltaBytes / 1024 / 1024 / (elapsedMs / 1000)
}

export function formatDownloadSpeed(mbps: number | null): string {
  if (mbps === null) {
    return ''
  }

  return mbps >= 1 ? `${mbps.toFixed(1)} MB/s` : `${(mbps * 1024).toFixed(0)} KB/s`
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) {
    return '0 B'
  }

  const units = ['B', 'KB', 'MB', 'GB']
  const index = Math.min(units.length - 1, Math.floor(Math.log10(bytes) / 3))

  return `${(bytes / 1024 ** index).toFixed(index === 0 ? 0 : 1)} ${units[index]}`
}

export type VoiceEmotion = 'happy' | 'sad' | 'angry' | 'neutral' | 'thoughtful'

const EMOTION_LABELS: Record<VoiceEmotion, string> = {
  happy: 'Happy',
  sad: 'Sad',
  angry: 'Angry',
  neutral: 'Neutral',
  thoughtful: 'Thoughtful'
}

export function voiceEmotionLabel(emotion: VoiceEmotion): string {
  return EMOTION_LABELS[emotion]
}

/**
 * SenseVoice decorates transcripts with emotion tokens (`<|HAPPY|>` …) and
 * audio events; the gateway strips most of them, so when a decoration does
 * survive (or a backend returns an emotion envelope prop) this extracts it.
 */
export function parseVoiceEmotion(text: string): { clean: string; emotion: VoiceEmotion | null } {
  const clean = text
    .replace(/<\|[^|]*\|>/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
  const tagged = /<\|(happy|sad|angry|neutral|thoughtful)\|>/i.exec(text)

  if (tagged) {
    return { clean, emotion: tagged[1].toLowerCase() as VoiceEmotion }
  }

  return { clean, emotion: null }
}

/**
 * Subscribe to `audio:voice-pack-progress` events on the dashboard
 * `/api/events` channel. Resolves to an unsubscribe function. An absent
 * backend (older runtime) simply never fires — callers poll GET as fallback.
 */
export function subscribeVoicePackProgress(
  owner: OwnerScope | null,
  onEvent: (event: VoicePackProgressEvent) => void
): Promise<() => void> {
  return (async () => {
    const url = await resolveSiblingWsUrl(owner ?? {}, '/api/events').catch(() => null)

    if (!url) {
      return () => {}
    }

    const channelUrl = new URL(url.toString())

    if (owner?.profile && !channelUrl.searchParams.has('profile')) {
      channelUrl.searchParams.set('profile', owner.profile)
    }

    channelUrl.searchParams.set('channel', VOICE_PACK_EVENT_CHANNEL)
    const ws = new WebSocket(channelUrl.toString())

    ws.onmessage = event => {
      try {
        const payload = JSON.parse(String(event.data)) as Partial<VoicePackProgressEvent>

        if (payload?.type === VOICE_PACK_PROGRESS_EVENT && payload.pack_id) {
          onEvent(payload as VoicePackProgressEvent)
        }
      } catch {
        // Non-JSON channel frames are not ours; ignore.
      }
    }

    return () => {
      ws.onmessage = null
      ws.close()
    }
  })()
}
