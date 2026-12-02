import { useI18n } from '@/i18n'

import type { HostedPhase } from './types'

/**
 * The app no longer offers a hosted-account sign-in: authentication is direct
 * API keys or local endpoints. The only remaining state worth a line is a
 * managed connector surface the current backend cannot reach at all.
 */
export function HostedNotice({ phase }: { phase: HostedPhase }) {
  const { t } = useI18n()

  if (phase !== 'unavailable') {
    return null
  }

  return <p className="shrink-0 text-[0.7rem] text-(--ui-text-tertiary)">{t.connectorsPage.page.managedUnavailable}</p>
}
