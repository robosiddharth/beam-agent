import type { BillingBlock } from '@beam/shared'
import { atom } from 'nanostores'

import { openExternalLink } from '@/lib/external-link'

/**
 * The active inference billing wall, if any. Set from the gateway
 * `message.complete` / `error` event when a turn fails with
 * `FailoverReason.billing` (see `agent/billing_links.py`). One global slot: a
 * credit wall on the active session's provider is the whole app's problem, and
 * the newest block wins. Cleared when a new turn starts or the user dismisses.
 */
export interface ActiveBillingBlock {
  block: BillingBlock
  sessionId: string
  at: number
}

export const $billingBlock = atom<ActiveBillingBlock | null>(null)

export function setBillingBlock(sessionId: string, block: BillingBlock): void {
  $billingBlock.set({ at: Date.now(), block, sessionId })
}

export function clearBillingBlock(sessionId?: string): void {
  const current = $billingBlock.get()

  if (!current) {
    return
  }

  // A scoped clear (new turn on session X) must not wipe a block raised by a
  // different session's provider.
  if (sessionId && current.sessionId !== sessionId) {
    return
  }

  $billingBlock.set(null)
}

/**
 * A billing wall's only recovery action: deep-link a third-party provider to
 * its own billing console. Beam hosts no billing surface, so a block with no
 * provider billing URL (including the legacy hosted-provider route) has no
 * action beyond dismissing the notice.
 */
export function runBillingRecovery(block: BillingBlock): void {
  if (block.is_beam || !block.billing_url) {
    return
  }

  openExternalLink(block.billing_url)
}

/** The CTA label for a recoverable block, or `undefined` when there is nowhere to go. */
export function billingCtaLabel(block: BillingBlock, copy: { addCredits: string }): string | undefined {
  return block.is_beam || !block.billing_url ? undefined : copy.addCredits
}
