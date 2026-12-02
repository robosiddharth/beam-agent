import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { browserDictationAvailable, openBrowserDictationStream } from './voice-stream'

interface SpokenResult {
  isFinal: boolean
  transcript: string
}

/** Minimal Web Speech recognizer: the test drives callbacks by hand. */
class FakeRecognition {
  static instances: FakeRecognition[] = []
  static throwOnStart = false

  continuous = false
  interimResults = false
  lang = ''
  started = 0
  stopped = 0
  aborted = 0
  onresult: ((event: unknown) => void) | null = null
  onerror: ((event: { error?: string }) => void) | null = null
  onend: (() => void) | null = null

  constructor() {
    FakeRecognition.instances.push(this)
  }

  start() {
    if (FakeRecognition.throwOnStart) {
      throw new Error('microphone denied')
    }

    this.started += 1
  }

  stop() {
    this.stopped += 1
  }

  abort() {
    this.aborted += 1
  }

  /** Deliver a result list the way Chromium does: index 0 carries the transcript. */
  speak(items: SpokenResult[], resultIndex = 0) {
    this.onresult?.({
      resultIndex,
      results: items.map(item => Object.assign([{ transcript: item.transcript }], { isFinal: item.isFinal }))
    })
  }

  end() {
    this.onend?.()
  }

  fail(code: string) {
    this.onerror?.({ error: code })
  }
}

function installRecognition() {
  ;(window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition = FakeRecognition
}

describe('openBrowserDictationStream', () => {
  beforeEach(() => {
    FakeRecognition.instances = []
    FakeRecognition.throwOnStart = false
  })

  afterEach(() => {
    delete (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition
    delete (window as unknown as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition
  })

  it('returns null and reports unavailable when the renderer has no recognizer', async () => {
    expect(browserDictationAvailable()).toBe(false)
    await expect(openBrowserDictationStream('en')).resolves.toBeNull()
  })

  it('detects the prefixed webkit constructor', async () => {
    ;(window as unknown as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition = FakeRecognition

    expect(browserDictationAvailable()).toBe(true)
    await expect(openBrowserDictationStream(null)).resolves.not.toBeNull()
    expect(FakeRecognition.instances[0].lang).toBe('')
  })

  it('configures a continuous interim recognizer with the language hint', async () => {
    installRecognition()

    const session = await openBrowserDictationStream('es-MX')

    expect(session).not.toBeNull()
    const recognition = FakeRecognition.instances[0]
    expect(recognition.continuous).toBe(true)
    expect(recognition.interimResults).toBe(true)
    expect(recognition.lang).toBe('es-MX')
    expect(recognition.started).toBe(1)
  })

  it('ignores PCM because the recognizer owns the mic', async () => {
    installRecognition()

    const session = (await openBrowserDictationStream('en'))!

    expect(() => session.pushAudio(new ArrayBuffer(8))).not.toThrow()
  })

  it('publishes partials and keeps finalized text across results', async () => {
    installRecognition()

    const partials: string[] = []
    await openBrowserDictationStream('en', text => partials.push(text))
    const recognition = FakeRecognition.instances[0]

    recognition.speak([{ transcript: 'hello', isFinal: false }])
    expect(partials.at(-1)).toBe('hello')

    recognition.speak([{ transcript: 'hello', isFinal: true }])
    expect(partials.at(-1)).toBe('hello')

    recognition.speak([{ transcript: 'world', isFinal: false }])
    expect(partials.at(-1)).toBe('hello world')
  })

  it('resolves the accumulated final transcript on stop', async () => {
    installRecognition()

    const session = (await openBrowserDictationStream('en'))!
    const recognition = FakeRecognition.instances[0]
    recognition.speak([{ transcript: 'hello', isFinal: true }])
    recognition.speak([{ transcript: 'world', isFinal: true }])

    const stopped = session.stop()
    expect(recognition.stopped).toBe(1)

    recognition.end()
    await expect(stopped).resolves.toBe('hello world')
  })

  it('restarts when silence ends the service mid-take', async () => {
    installRecognition()

    const session = (await openBrowserDictationStream('en'))!
    const recognition = FakeRecognition.instances[0]

    recognition.end()
    expect(recognition.started).toBe(2)

    recognition.speak([{ transcript: 'hello', isFinal: true }])
    const stopped = session.stop()
    recognition.end()
    await expect(stopped).resolves.toBe('hello')
  })

  it('does not treat a quiet take as an error', async () => {
    installRecognition()

    const session = (await openBrowserDictationStream('en'))!
    const recognition = FakeRecognition.instances[0]

    recognition.fail('no-speech')
    recognition.speak([{ transcript: 'hello', isFinal: true }])

    const stopped = session.stop()
    recognition.end()
    await expect(stopped).resolves.toBe('hello')
  })

  it('rejects stop with the recognizer error', async () => {
    installRecognition()

    const session = (await openBrowserDictationStream('en'))!
    FakeRecognition.instances[0].fail('network')

    await expect(session.stop()).rejects.toThrow('network')
  })

  it('treats an aborted recognizer as the transcript heard so far', async () => {
    installRecognition()

    const session = (await openBrowserDictationStream('en'))!
    const recognition = FakeRecognition.instances[0]
    recognition.speak([{ transcript: 'hello', isFinal: true }])
    recognition.fail('aborted')

    await expect(session.stop()).resolves.toBe('hello')
  })

  it('cancel aborts without waiting for a transcript', async () => {
    installRecognition()

    const session = (await openBrowserDictationStream('en'))!
    const recognition = FakeRecognition.instances[0]

    session.cancel()

    expect(recognition.aborted).toBe(1)
  })

  it('returns null when the recognizer refuses to start', async () => {
    installRecognition()
    FakeRecognition.throwOnStart = true

    await expect(openBrowserDictationStream('en')).resolves.toBeNull()
  })
})
