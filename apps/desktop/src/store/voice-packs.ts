import { atom } from 'nanostores'

import { readKey, storedBoolean } from '@/lib/storage'
import type { VoiceEmotion, VoicePackId, VoicePackStatus } from '@/lib/voice-packs'

/** Active voice pack (backend `voice.active_pack` mirror); null until first fetch. */
export const $activeVoicePack = atom<VoicePackId | null>(null)
export const $voicePacks = atom<VoicePackStatus[]>([])
/** Whether the first-run Voice Setup dialog is open. */
export const $voicePackSetupOpen = atom(false)
/** Last emotion heard by SenseVoiceSmall (shown in the voice status pill). */
export const $voiceEmotion = atom<VoiceEmotion | null>(null)

// First-run flag: the setup dialog opens on the first mic press instead of
// starting a call. Device-local (a profile's backend choice is config-owned).
const SETUP_SEEN_KEY = 'beam.desktop.voiceSetupSeen'
export const $voiceSetupSeen = atom<boolean>(storedBoolean(SETUP_SEEN_KEY, false))

/** True once the user has seen and dismissed/acted on the first-run dialog. */
export function setVoiceSetupSeen() {
  if (readKey(SETUP_SEEN_KEY) === null) {
    try {
      window.localStorage.setItem(SETUP_SEEN_KEY, '1')
    } catch {
      // storage unavailable (private mode): keep the in-memory flag only.
    }
  }

  $voiceSetupSeen.set(true)
}

export function openVoicePackSetup() {
  $voicePackSetupOpen.set(true)
}

export function closeVoicePackSetup() {
  $voicePackSetupOpen.set(false)
  setVoiceSetupSeen()
}
