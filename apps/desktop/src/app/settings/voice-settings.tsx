import { useStore } from '@nanostores/react'
import { useEffect, useMemo, useRef, useState } from 'react'

import { type ProfileScope, profileScopeKey, saveBeamConfigRecord } from '@/beam'
import { Button } from '@/components/ui/button'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Slider } from '@/components/ui/slider'
import { triggerHaptic } from '@/lib/haptics'
import { Download, Mic, Play, Zap } from '@/lib/icons'
import {
  fetchVoicePacks,
  fetchVoicePreview,
  selectVoicePack,
  VOICE_CATALOG,
  VOICE_PACK_PREVIEW_TEXT,
  type VoicePackId
} from '@/lib/voice-packs'
import { notifyError } from '@/store/notifications'
import { $activeVoicePack, $voicePacks, openVoicePackSetup } from '@/store/voice-packs'
import type { BeamConfigRecord } from '@/types/beam'

import { beamConfigCacheWriter, useBeamConfigRecord } from '../hooks/use-config-record'

import { diffConfig, getNested, setNested } from './helpers'
import { ListRow, SettingsSection } from './primitives'

const VOICE_KEY_BY_PACK: Record<VoicePackId, string> = {
  'beam-pack': 'tts.kokoro.voice',
  'online-free': 'tts.edge.voice',
  'offline-lightweight': 'tts.kokoro.voice',
  'offline-studio': 'tts.kokoro.voice'
}

const SPEED_MIN = 0.8
const SPEED_MAX = 1.5
const SENSITIVITY_MIN = 50
const SENSITIVITY_MAX = 600

function numberOr(value: unknown, fallback: number): number {
  const number = Number(value)

  return Number.isFinite(number) ? number : fallback
}

export type VoiceProviderTier = 'beam' | 'local' | 'cloud'

const TIER_OPTIONS: { id: VoiceProviderTier; label: string }[] = [
  { id: 'beam', label: 'Beam Pack' },
  { id: 'local', label: 'Local Models' },
  { id: 'cloud', label: 'Cloud Providers' }
]

/**
 * Voice settings structured in the tri-tier providers format:
 *   1. Beam Pack — Flagship full-duplex low-RAM (<1 GB) conversational voice stack
 *   2. Local Models — Modular standalone local components (Kokoro, Whisper, SenseVoice)
 *   3. Cloud Providers — Online services (ElevenLabs, OpenAI, Gemini, Groq, Mistral, xAI)
 */
export function VoiceSettingsPanel({ profile }: { profile?: ProfileScope }) {
  const activePack = useStore($activeVoicePack)
  const packs = useStore($voicePacks)
  const profileName = typeof profile === 'string' ? profile : (profile?.profile ?? null)
  const scopeKey = profile == null ? null : profileScopeKey(profile)
  // eslint-disable-next-line react-hooks/exhaustive-deps -- scopeKey is the identity of `profile`
  const writeConfigCache = useMemo(() => beamConfigCacheWriter(profile), [scopeKey])
  const { data: loadedConfig, writeScope } = useBeamConfigRecord(profile)

  const [draftSpeed, setDraftSpeed] = useState(1)
  const [draftSensitivity, setDraftSensitivity] = useState(200)
  const [baseline, setBaseline] = useState<BeamConfigRecord | null>(null)
  const [saveVersion, setSaveVersion] = useState(0)
  const [previewing, setPreviewing] = useState(false)
  const seeded = useRef(false)

  // eslint-disable-next-line no-restricted-syntax -- one-shot config seed flag
  useEffect(() => {
    if (loadedConfig && !seeded.current) {
      seeded.current = true
      setBaseline(loadedConfig)
      setDraftSpeed(numberOr(getNested(loadedConfig, 'tts.speed'), 1))
      setDraftSensitivity(numberOr(getNested(loadedConfig, 'voice.silence_threshold'), 200))
    }
  }, [loadedConfig])

  // Fetch the pack status once so the segmented control knows the active engine.
  useEffect(() => {
    void fetchVoicePacks({ profile: profileName })
      .then(response => {
        $voicePacks.set(response.packs)
        $activeVoicePack.set((response.active_pack as VoicePackId) || 'beam-pack')
      })
      .catch(() => {})
  }, [profileName])

  const [draftConfig, setDraftConfig] = useState<BeamConfigRecord | null>(null)

  useEffect(() => {
    if (!draftConfig || saveVersion === 0) {
      return
    }

    const timeout = window.setTimeout(() => {
      void saveBeamConfigRecord(diffConfig(baseline ?? {}, draftConfig), writeScope ?? profile)
        .then(() => {
          setBaseline(draftConfig)
          writeConfigCache(draftConfig)
        })
        .catch(error => notifyError(error, 'Could not save voice settings'))
    }, 550)

    return () => window.clearTimeout(timeout)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- see VoiceProviderFields
  }, [draftConfig, scopeKey, saveVersion, writeConfigCache, writeScope])

  const writeSetting = (key: string, value: unknown) => {
    setDraftConfig(previous => {
      const base = previous ?? baseline ?? {}

      return setNested(base, key, value)
    })
    setSaveVersion(version => version + 1)
  }

  // Determine current active tier
  const activeTier: VoiceProviderTier = useMemo(() => {
    if (activePack === 'beam-pack') {
      return 'beam'
    }

    if (activePack === 'offline-lightweight' || activePack === 'offline-studio') {
      return 'local'
    }

    const ttsProv = loadedConfig ? String(getNested(loadedConfig, 'tts.provider') ?? '') : ''

    if (['elevenlabs', 'openai', 'gemini', 'mistral', 'xai', 'groq', 'deepinfra'].includes(ttsProv)) {
      return 'cloud'
    }

    return activePack === 'online-free' ? 'cloud' : 'beam'
  }, [activePack, loadedConfig])

  const packForTier: VoicePackId = useMemo(() => {
    if (activeTier === 'beam') {
      return 'beam-pack'
    }

    if (activeTier === 'local') {
      return activePack === 'offline-studio' ? 'offline-studio' : 'offline-lightweight'
    }

    return 'online-free'
  }, [activeTier, activePack])

  const packInstalled = packForTier === 'online-free' || Boolean(packs.find(p => p.pack_id === packForTier)?.installed)

  const onTierChange = (next: VoiceProviderTier) => {
    triggerHaptic('selection')

    if (next === 'beam') {
      const beamStatus = packs.find(p => p.pack_id === 'beam-pack')

      if (beamStatus?.installed) {
        void selectVoicePack('beam-pack', { profile: profileName })
          .then(() => fetchVoicePacks({ profile: profileName }))
          .then(response => {
            $voicePacks.set(response.packs)
            $activeVoicePack.set('beam-pack')
          })
          .catch(error => notifyError(error, 'Could not switch to Beam Pack'))
      } else {
        openVoicePackSetup()
      }

      return
    }

    if (next === 'local') {
      const targetLocal = activePack === 'offline-studio' ? 'offline-studio' : 'offline-lightweight'
      const localStatus = packs.find(p => p.pack_id === targetLocal)

      if (localStatus?.installed) {
        void selectVoicePack(targetLocal, { profile: profileName })
          .then(() => fetchVoicePacks({ profile: profileName }))
          .then(response => {
            $voicePacks.set(response.packs)
            $activeVoicePack.set(targetLocal)
          })
          .catch(error => notifyError(error, 'Could not switch to Local Models'))
      } else {
        openVoicePackSetup()
      }

      return
    }

    if (next === 'cloud') {
      void selectVoicePack('online-free', { profile: profileName })
        .then(() => fetchVoicePacks({ profile: profileName }))
        .then(response => {
          $voicePacks.set(response.packs)
          $activeVoicePack.set('online-free')
        })
        .catch(error => notifyError(error, 'Could not switch to Cloud Providers'))
    }
  }

  const voiceKey = VOICE_KEY_BY_PACK[packForTier]
  const storedVoice = loadedConfig ? String(getNested(loadedConfig, voiceKey) ?? '') : ''
  const voiceOptions = VOICE_CATALOG[packForTier] || VOICE_CATALOG['beam-pack']
  const voiceValue = voiceOptions.some(v => v.id === storedVoice) ? storedVoice : (voiceOptions[0]?.id ?? '')

  const onPreview = () => {
    setPreviewing(true)

    void (async () => {
      try {
        const dataUrl = await fetchVoicePreview({ profile: profileName }).catch(() => null)

        if (dataUrl) {
          await new Audio(dataUrl).play()
        } else if (packForTier === 'online-free' && typeof window !== 'undefined' && 'speechSynthesis' in window) {
          window.speechSynthesis.cancel()
          window.speechSynthesis.speak(new SpeechSynthesisUtterance(VOICE_PACK_PREVIEW_TEXT))
        } else {
          notifyError(new Error('Preview is unavailable while this engine is not ready'), 'Voice preview')
        }
      } catch (error) {
        if (packForTier === 'online-free' && typeof window !== 'undefined' && 'speechSynthesis' in window) {
          window.speechSynthesis.cancel()
          window.speechSynthesis.speak(new SpeechSynthesisUtterance(VOICE_PACK_PREVIEW_TEXT))
        } else {
          notifyError(error, 'Voice preview')
        }
      } finally {
        setPreviewing(false)
      }
    })()
  }

  return (
    <SettingsSection icon={Mic} title="Voice engine">
      <ListRow
        action={<SegmentedControl onChange={onTierChange} options={TIER_OPTIONS} value={activeTier} />}
        description="Choose your voice provider tier: Beam Pack (Flagship full-duplex under 1GB RAM), Local Models (offline modular), or Cloud Providers."
        title="Provider tier"
      />

      {/* Hero Badge for Beam Pack */}
      {activeTier === 'beam' && (
        <div className="my-2 rounded-lg border border-primary/20 bg-primary/5 p-3 text-xs">
          <div className="flex items-center gap-2 font-medium text-primary">
            <Zap className="h-4 w-4" />
            <span>Beam Pack &middot; Flagship Full-Duplex Engine</span>
          </div>
          <p className="mt-1 text-muted-foreground">
            Ultra-low RAM (&lt;1 GB Max, 380&ndash;600 MB typical) with sub-400ms turn-taking latency. Zero PyTorch.
          </p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <span className="rounded bg-background px-2 py-0.5 text-[10px] font-medium border border-border">
              WebRTC AEC3 Echo Cancellation
            </span>
            <span className="rounded bg-background px-2 py-0.5 text-[10px] font-medium border border-border">
              Causal Neural Denoising
            </span>
            <span className="rounded bg-background px-2 py-0.5 text-[10px] font-medium border border-border">
              Silero VAD + Smart Turn v3
            </span>
            <span className="rounded bg-background px-2 py-0.5 text-[10px] font-medium border border-border">
              Sub-60ms Barge-In
            </span>
            <span className="rounded bg-background px-2 py-0.5 text-[10px] font-medium border border-border">
              Honest Context Ledger
            </span>
          </div>
        </div>
      )}

      {/* Local Models sub-switcher */}
      {activeTier === 'local' && (
        <ListRow
          action={
            <div className="flex items-center gap-2">
              <Select
                onValueChange={value => {
                  void selectVoicePack(value, { profile: profileName })
                    .then(() => fetchVoicePacks({ profile: profileName }))
                    .then(response => {
                      $voicePacks.set(response.packs)
                      $activeVoicePack.set(value as VoicePackId)
                    })
                    .catch(error => notifyError(error, 'Could not switch local pack'))
                }}
                value={activePack === 'offline-studio' ? 'offline-studio' : 'offline-lightweight'}
              >
                <SelectTrigger className="min-w-48">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="offline-lightweight">Lightweight (Kokoro + SenseVoice)</SelectItem>
                  <SelectItem value="offline-studio">Studio (Kokoro FP32 + Whisper Turbo)</SelectItem>
                </SelectContent>
              </Select>
            </div>
          }
          description="Select between low-RAM Lightweight (&lt;600 MB) or maximum accuracy Studio (&lt;1.7 GB)."
          title="Local model pack"
        />
      )}

      {/* Cloud Providers sub-info */}
      {activeTier === 'cloud' && (
        <ListRow
          action={
            <div className="flex items-center gap-2">
              <Select
                onValueChange={value => {
                  if (value === 'edge') {
                    void selectVoicePack('online-free', { profile: profileName })
                      .then(() => fetchVoicePacks({ profile: profileName }))
                      .then(response => {
                        $voicePacks.set(response.packs)
                        $activeVoicePack.set('online-free')
                      })
                  } else {
                    writeSetting('tts.provider', value)
                  }
                }}
                value={loadedConfig ? String(getNested(loadedConfig, 'tts.provider') ?? 'edge') : 'edge'}
              >
                <SelectTrigger className="min-w-44">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="edge">Edge TTS (Free Online)</SelectItem>
                  <SelectItem value="elevenlabs">ElevenLabs</SelectItem>
                  <SelectItem value="openai">OpenAI TTS</SelectItem>
                  <SelectItem value="gemini">Google Gemini</SelectItem>
                  <SelectItem value="mistral">Mistral Voice</SelectItem>
                  <SelectItem value="xai">xAI Grok Voice</SelectItem>
                </SelectContent>
              </Select>
            </div>
          }
          description="Cloud voice API for synthesis. API keys can be managed in Settings &rarr; Keys."
          title="Cloud service"
        />
      )}

      {!packInstalled && (
        <ListRow
          action={
            <Button onClick={openVoicePackSetup} size="sm" variant="outline">
              <Download />
              Download {activeTier === 'beam' ? 'Beam Pack' : 'pack'}
            </Button>
          }
          description={`The active ${activeTier === 'beam' ? 'Beam Pack' : 'offline model pack'} is not downloaded yet.`}
          title="Pack missing"
        />
      )}

      <div className="grid gap-1">
        <ListRow
          action={
            <div className="flex items-center gap-1.5">
              <Select onValueChange={value => writeSetting(voiceKey, value)} value={voiceValue}>
                <SelectTrigger className="min-w-44">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {voiceOptions.map(voice => (
                    <SelectItem key={voice.id} value={voice.id}>
                      {voice.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button disabled={previewing} onClick={onPreview} size="sm" variant="ghost">
                <Play />
                Preview
              </Button>
            </div>
          }
          description="Voice used for spoken replies."
          title="Voice"
        />
        <ListRow
          action={
            <div className="flex items-center gap-2">
              <Slider
                aria-label="Speech speed"
                max={SPEED_MAX}
                min={SPEED_MIN}
                onChange={event => {
                  const value = Number(event.target.value)
                  setDraftSpeed(value)
                  writeSetting('tts.speed', value)
                }}
                step={0.05}
                value={draftSpeed}
              />
              <span className="w-10 text-right text-xs text-muted-foreground tabular-nums">
                {draftSpeed.toFixed(2)}×
              </span>
            </div>
          }
          description="How fast replies are spoken."
          title="Speech speed"
        />
        <ListRow
          action={
            <div className="flex items-center gap-2">
              <Slider
                aria-label="Microphone sensitivity"
                max={SENSITIVITY_MAX}
                min={SENSITIVITY_MIN}
                onChange={event => {
                  const value = Number(event.target.value)
                  setDraftSensitivity(value)
                  writeSetting('voice.silence_threshold', value)
                }}
                step={10}
                value={draftSensitivity}
              />
              <span className="w-12 text-right text-xs text-muted-foreground tabular-nums">{draftSensitivity}</span>
            </div>
          }
          description="Higher means quieter rooms still register speech (VAD silence threshold)."
          title="Microphone sensitivity"
        />
      </div>
      <Button className="mt-2" onClick={openVoicePackSetup} size="sm" variant="ghost">
        <Download />
        Manage Voice Packs
      </Button>
    </SettingsSection>
  )
}
