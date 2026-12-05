import { atom } from 'nanostores'

export type SiriVoiceStatus = 'idle' | 'listening' | 'transcribing' | 'thinking' | 'speaking' | 'interrupted'

export interface VoiceOverlayState {
  open: boolean
  minimized: boolean
  status: SiriVoiceStatus
  level: number // 0.0 to 1.0
  userTranscript: string
  assistantTranscript: string
  muted: boolean
  engineName: string
  latencyMs?: number
  onToggleMute?: () => void
  onInterrupt?: () => void
  onEnd?: () => void
}

const DEFAULT_STATE: VoiceOverlayState = {
  open: false,
  minimized: false,
  status: 'idle',
  level: 0,
  userTranscript: '',
  assistantTranscript: '',
  muted: false,
  engineName: 'Beam Pack',
  latencyMs: undefined,
  onToggleMute: undefined,
  onInterrupt: undefined,
  onEnd: undefined
}

export const $voiceOverlayState = atom<VoiceOverlayState>(DEFAULT_STATE)

export function openVoiceOverlay(initialState?: Partial<VoiceOverlayState>) {
  $voiceOverlayState.set({
    ...$voiceOverlayState.get(),
    ...initialState,
    open: true
  })
}

export function closeVoiceOverlay() {
  const current = $voiceOverlayState.get()
  current.onEnd?.()
  $voiceOverlayState.set({
    ...current,
    open: false,
    level: 0,
    status: 'idle',
    userTranscript: '',
    assistantTranscript: ''
  })
}

export function toggleVoiceOverlay() {
  const current = $voiceOverlayState.get()

  if (current.open) {
    closeVoiceOverlay()
  } else {
    openVoiceOverlay()
  }
}

export function toggleVoiceOverlayMinimized() {
  const current = $voiceOverlayState.get()
  $voiceOverlayState.set({
    ...current,
    minimized: !current.minimized
  })
}

export function setVoiceOverlayStatus(status: SiriVoiceStatus) {
  $voiceOverlayState.set({
    ...$voiceOverlayState.get(),
    status
  })
}

export function setVoiceOverlayLevel(level: number) {
  const clamped = Math.max(0, Math.min(1, level))
  $voiceOverlayState.set({
    ...$voiceOverlayState.get(),
    level: clamped
  })
}

export function setVoiceOverlayTranscripts(transcripts: { user?: string; assistant?: string }) {
  const current = $voiceOverlayState.get()
  $voiceOverlayState.set({
    ...current,
    userTranscript: transcripts.user !== undefined ? transcripts.user : current.userTranscript,
    assistantTranscript: transcripts.assistant !== undefined ? transcripts.assistant : current.assistantTranscript
  })
}

export function setVoiceOverlayMuted(muted: boolean) {
  $voiceOverlayState.set({
    ...$voiceOverlayState.get(),
    muted
  })
}

export function updateVoiceOverlayHandlers(handlers: {
  onToggleMute?: () => void
  onInterrupt?: () => void
  onEnd?: () => void
}) {
  $voiceOverlayState.set({
    ...$voiceOverlayState.get(),
    ...handlers
  })
}
