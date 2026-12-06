/**
 * Privacy acknowledgement state — local only, minimum required.
 *
 * Scope: one entry per model-provider slug. A change of disclosure version or
 * provider invalidates prior acknowledgement so a materially changed disclosure
 * is shown again. No prompts, conversations, or credentials are stored.
 */

export const PRIVACY_DISCLOSURE_VERSION = 'v1'
export const PRIVACY_ACK_STORAGE_KEY = 'beam-privacy-acknowledged-v1'

type AckMap = Record<string, string>

function safeRead(): AckMap {
  try {
    if (typeof window === 'undefined' || !window.localStorage) {
      return {}
    }
    const raw = window.localStorage.getItem(PRIVACY_ACK_STORAGE_KEY)

    if (!raw) {
      return {}
    }
    const parsed: unknown = JSON.parse(raw)

    if (!parsed || typeof parsed !== 'object') {
      return {}
    }

    return parsed as AckMap
  } catch {
    return {}
  }
}

function safeWrite(map: AckMap): void {
  try {
    if (typeof window === 'undefined' || !window.localStorage) {
      return
    }
    window.localStorage.setItem(PRIVACY_ACK_STORAGE_KEY, JSON.stringify(map))
  } catch {
    // localStorage unavailable — degrade silently; disclosure will reappear.
  }
}

export function needsPrivacyAcknowledgement(providerSlug: string, version = PRIVACY_DISCLOSURE_VERSION): boolean {
  const key = (providerSlug ?? '').trim().toLowerCase()

  if (!key) {
    return true
  }
  const map = safeRead()

  return map[key] !== version
}

export function acknowledgePrivacy(providerSlug: string, version = PRIVACY_DISCLOSURE_VERSION): void {
  const key = (providerSlug ?? '').trim().toLowerCase()

  if (!key) {
    return
  }
  const map = safeRead()
  map[key] = version
  safeWrite(map)
}

export function readAllPrivacyAcknowledgements(): AckMap {
  return { ...safeRead() }
}
