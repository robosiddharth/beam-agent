import type { ResolvedOwner } from '@/beam'
import { resolveSiblingWsUrl } from '@/lib/sibling-ws-url'

/**
 * Live dictation STT: mic PCM streams to the host's `/api/audio/transcribe-stream` WebSocket
 * WHILE the user speaks; partial text arrives as it is recognized and the transcript lands right
 * at end of recording (server contract: `beam_cli/web_routers/audio.py`). Provider keys never
 * leave the host, and the host resamples, so the client sends the AudioContext's own rate.
 *
 *   client → {"sample_rate": N}, then binary s16le mono PCM frames, {"eos": true}
 *   server → {"type":"partial","text"}, {"type":"final","transcript"}, {"type":"error","message"}
 *
 * Any failure (older backend, provider without a live wire, socket drop) resolves to `null` or
 * rejects stop(); the caller then transcribes its recorded blob exactly as before.
 *
 * `openBrowserDictationStream` is the 100% free, zero-key alternative (`voice.online_free`): the
 * renderer's own `webkitSpeechRecognition` hears the mic directly, so no audio ever leaves the
 * machine and no provider credential is involved.
 */

/** Narrow structural view of the Web Speech API (Electron/Chromium ships it unprefixed or as webkit). */
interface SpeechRecognitionResultLike {
  readonly isFinal: boolean
  readonly [index: number]: { readonly transcript: string } | undefined
}

interface SpeechRecognitionResultListLike {
  readonly length: number
  readonly [index: number]: SpeechRecognitionResultLike | undefined
}

interface SpeechRecognitionEventLike {
  readonly resultIndex: number
  readonly results: SpeechRecognitionResultListLike
}

interface SpeechRecognitionLike {
  continuous: boolean
  interimResults: boolean
  lang: string
  start: () => void
  stop: () => void
  abort: () => void
  onresult: ((event: SpeechRecognitionEventLike) => void) | null
  onerror: ((event: { readonly error?: string }) => void) | null
  onend: (() => void) | null
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike

export interface DictationStreamSession {
  /** Feed one PCM chunk (s16le mono at the announced rate). No-op once settled. */
  pushAudio: (chunk: ArrayBuffer) => void
  /** End the recording; resolves with the final transcript ('' = heard nothing). */
  stop: () => Promise<string>
  /** Abort without a transcript (cancel / unmount). */
  cancel: () => void
}

const OPEN_TIMEOUT_MS = 5_000

export async function openDictationStream(
  owner: ResolvedOwner,
  sampleRate: number,
  onPartial?: (text: string) => void
): Promise<DictationStreamSession | null> {
  let url: URL

  try {
    url = new URL(await resolveSiblingWsUrl(owner, '/api/audio/transcribe-stream'))
  } catch {
    return null
  }

  // A registry-minted URL may already carry the backend-namespace profile; keep it.
  if (owner.profile && !url.searchParams.has('profile')) {
    url.searchParams.set('profile', owner.profile)
  }

  const ws = new WebSocket(url.toString())
  ws.binaryType = 'arraybuffer'

  let settled = false
  let failure: Error | null = null
  let pending: { reject: (error: Error) => void; resolve: (text: string) => void } | null = null

  const settle = (outcome: Error | string) => {
    if (settled) {
      return
    }

    settled = true

    if (typeof outcome !== 'string') {
      failure = outcome
      pending?.reject(outcome)
    } else {
      pending?.resolve(outcome)
    }

    pending = null
  }

  ws.onmessage = event => {
    let message: { message?: string; text?: string; transcript?: string; type?: string }

    try {
      message = JSON.parse(String(event.data)) as typeof message
    } catch {
      return
    }

    if (message.type === 'partial' && typeof message.text === 'string') {
      onPartial?.(message.text)
    } else if (message.type === 'final') {
      settle((message.transcript ?? '').trim())
      ws.close()
    } else if (message.type === 'error') {
      settle(new Error(message.message || 'live transcription failed'))
      ws.close()
    }
  }

  const opened = await new Promise<boolean>(resolve => {
    const timer = window.setTimeout(() => resolve(false), OPEN_TIMEOUT_MS)

    ws.onopen = () => {
      window.clearTimeout(timer)
      resolve(true)
    }

    ws.onerror = () => {
      window.clearTimeout(timer)
      resolve(false)
    }
  })

  ws.onclose = () => settle(new Error('live transcription connection closed'))

  if (!opened || settled) {
    ws.close()

    return null
  }

  ws.send(JSON.stringify({ sample_rate: sampleRate }))

  return {
    pushAudio: chunk => {
      if (!settled && ws.readyState === WebSocket.OPEN) {
        ws.send(chunk)
      }
    },
    stop: () =>
      new Promise<string>((resolve, reject) => {
        if (settled) {
          reject(failure ?? new Error('live transcription already ended'))

          return
        }

        pending = { reject, resolve }
        ws.send(JSON.stringify({ eos: true }))
      }),
    cancel: () => {
      settled = true
      pending = null
      ws.close()
    }
  }
}

function recognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') {
    return null
  }

  const scope = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor
    webkitSpeechRecognition?: SpeechRecognitionCtor
  }

  return scope.SpeechRecognition ?? scope.webkitSpeechRecognition ?? null
}

/** Whether this renderer can dictate without a key or a backend stream (`voice.online_free`). */
export function browserDictationAvailable(): boolean {
  return recognitionCtor() !== null
}

/**
 * Dictation through the renderer's native speech recognizer. No PCM is consumed (the recognizer
 * owns the mic), so `pushAudio` is a no-op; partials and the final transcript arrive through the
 * same `DictationStreamSession` contract as the socket-backed session. A recognizer that ends on
 * silence mid-take is restarted while the user is still recording, so only `stop()` finalizes.
 */
export async function openBrowserDictationStream(
  lang: null | string | undefined,
  onPartial?: (text: string) => void
): Promise<DictationStreamSession | null> {
  const Recognition = recognitionCtor()

  if (!Recognition) {
    return null
  }

  const recognition = new Recognition()
  recognition.continuous = true
  recognition.interimResults = true

  if (lang) {
    recognition.lang = lang
  }

  let finalText = ''
  let interimText = ''
  let settled = false
  let settledText: string | null = null
  let stopping = false
  let failure: Error | null = null
  let pending: { reject: (error: Error) => void; resolve: (text: string) => void } | null = null

  const publish = () => {
    onPartial?.([finalText, interimText].filter(Boolean).join(' ').trim())
  }

  const settle = (outcome: Error | string) => {
    if (settled) {
      return
    }

    settled = true

    if (typeof outcome === 'string') {
      settledText = outcome
      pending?.resolve(outcome)
    } else {
      failure = outcome
      pending?.reject(outcome)
    }

    pending = null
  }

  recognition.onresult = event => {
    let interim = ''

    for (let index = event.resultIndex; index < event.results.length; index += 1) {
      const result = event.results[index]
      const transcript = result?.[0]?.transcript ?? ''

      if (result?.isFinal) {
        finalText = [finalText, transcript].filter(Boolean).join(' ').trim()
      } else {
        interim = [interim, transcript].filter(Boolean).join(' ').trim()
      }
    }

    interimText = interim
    publish()
  }

  recognition.onerror = event => {
    const code = event?.error || 'browser speech recognition failed'

    // A quiet take is not a failure: onend restarts while the user still holds the button.
    if (code === 'no-speech') {
      return
    }

    settle(code === 'aborted' ? finalText.trim() : new Error(code))
  }

  recognition.onend = () => {
    if (settled || stopping) {
      settle(finalText.trim())

      return
    }

    try {
      recognition.start() // silence ended the service's session, not the user's take
    } catch {
      settle(finalText.trim())
    }
  }

  try {
    recognition.start()
  } catch {
    return null
  }

  return {
    pushAudio: () => {},
    stop: () =>
      new Promise<string>((resolve, reject) => {
        if (settled) {
          // `aborted`/cancel can land before stop(); whatever was heard is still a transcript.
          if (failure) {
            reject(failure)
          } else {
            resolve(settledText ?? finalText.trim())
          }

          return
        }

        pending = { reject, resolve }
        stopping = true

        try {
          recognition.stop()
        } catch {
          settle(finalText.trim())
        }
      }),
    cancel: () => {
      settled = true
      pending = null
      stopping = true

      try {
        recognition.abort()
      } catch {
        // abort() on an already-ended recognizer needs no follow-up.
      }
    }
  }
}
