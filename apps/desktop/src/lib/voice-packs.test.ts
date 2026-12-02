import { describe, expect, it } from 'vitest'

import {
  downloadSpeedMbps,
  formatBytes,
  formatDownloadSpeed,
  parseVoiceEmotion,
  VOICE_CATALOG,
  VOICE_PACK_EVENT_CHANNEL,
  VOICE_PACK_PROGRESS_EVENT,
  voiceEmotionLabel,
  voicePackEndpoint
} from './voice-packs'

describe('voice-packs helpers', () => {
  it('normalizes pack ids and rejects unknown ones', () => {
    expect(voicePackEndpoint('beam-pack')).toBe('beam-pack')
    expect(voicePackEndpoint('online-free')).toBe('online-free')
    expect(voicePackEndpoint('offline-studio')).toBe('offline-studio')
    expect(voicePackEndpoint('bogus')).toBeNull()
    expect(voicePackEndpoint('')).toBeNull()
  })

  it('every pack has at least one selectable voice', () => {
    for (const packId of ['beam-pack', 'online-free', 'offline-lightweight', 'offline-studio'] as const) {
      expect(VOICE_CATALOG[packId].length).toBeGreaterThan(0)
    }
  })

  it('computes download speed and formats it', () => {
    expect(downloadSpeedMbps(1000, 1024 * 1024)).toBe(1)
    expect(downloadSpeedMbps(0, 1024)).toBeNull()
    expect(downloadSpeedMbps(500, 0)).toBeNull()
    expect(formatDownloadSpeed(1)).toBe('1.0 MB/s')
    expect(formatDownloadSpeed(0.5)).toBe('512 KB/s')
    expect(formatDownloadSpeed(null)).toBe('')
  })

  it('formats bytes', () => {
    expect(formatBytes(0)).toBe('0 B')
    expect(formatBytes(362 * 1024 * 1024)).toMatch(/MB|GB/)
  })

  it('parses SenseVoice emotion tokens and strips decorations', () => {
    const parsed = parseVoiceEmotion('Hello world <|HAPPY|><|APPLAUSE|>')
    expect(parsed.emotion).toBe('happy')
    expect(parsed.clean).toBe('Hello world')
    expect(parseVoiceEmotion('plain text').emotion).toBeNull()
    expect(voiceEmotionLabel('thoughtful')).toBe('Thoughtful')
  })

  it('names the progress channel and event', () => {
    expect(VOICE_PACK_EVENT_CHANNEL).toBe('audio.voice-packs')
    expect(VOICE_PACK_PROGRESS_EVENT).toBe('audio:voice-pack-progress')
  })
})
