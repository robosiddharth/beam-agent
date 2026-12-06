import { useCallback, useState } from 'react'

import { type ProfileScope, saveBeamConfigRecord } from '@/beam'
import { Switch } from '@/components/ui/switch'
import { useI18n } from '@/i18n'
import { cn } from '@/lib/utils'
import { notify, notifyError } from '@/store/notifications'

import { beamConfigCacheWriter, useBeamConfigRecord } from '../hooks/use-config-record'

interface BrowserRealProfilePanelProps {
  /** Capabilities profile-scope override — the toggle reads/writes THIS
   *  profile's config.yaml instead of the app-wide active one. */
  profile?: ProfileScope
}

/** Shared with the Browser pane's first-open consent prompt, so both surfaces
 *  agree on what "on" means for `browser.use_real_profile`. */
export function readUseRealProfile(record: Record<string, unknown> | undefined): boolean {
  const browser = record?.browser

  if (browser && typeof browser === 'object' && !Array.isArray(browser)) {
    return Boolean((browser as Record<string, unknown>).use_real_profile)
  }

  return false
}

/**
 * The `browser.use_real_profile` consent policy cards.
 * Implements the worked example from the Beam Sovereign GUI Plan:
 * Two distinct choice cards:
 * 1. Clean Isolated Browser (Safe, ephemeral sandbox)
 * 2. Managed Snapshot of Real Profile (Sensitive, explicit consent)
 */
export function BrowserRealProfilePanel({ profile }: BrowserRealProfilePanelProps) {
  const { t } = useI18n()
  const copy = t.settings.toolsets.browserRealProfile
  const { data: config, writeScope } = useBeamConfigRecord(profile)
  const setConfig = beamConfigCacheWriter(profile)
  const [busy, setBusy] = useState(false)

  const enabled = readUseRealProfile(config)

  const toggle = useCallback(
    async (on: boolean) => {
      if (!config) {
        return
      }

      const browser =
        config.browser && typeof config.browser === 'object' && !Array.isArray(config.browser)
          ? (config.browser as Record<string, unknown>)
          : {}

      const next = { ...config, browser: { ...browser, use_real_profile: on } }

      setBusy(true)
      setConfig(next)

      try {
        await saveBeamConfigRecord({ browser: { use_real_profile: on } }, writeScope ?? profile)

        notify({
          kind: 'info',
          title: on ? copy.enabledTitle : copy.disabledTitle,
          message: on ? copy.enabledMessage : copy.disabledMessage
        })
      } catch (err) {
        setConfig(config)
        notifyError(err, copy.failedSave)
      } finally {
        setBusy(false)
      }
    },
    [config, copy, profile, setConfig, writeScope]
  )

  return (
    <div className="grid gap-3.5 mb-6">
      {/* Choice 1: Clean Isolated Browser */}
      <div
        className={cn(
          'relative flex flex-col justify-between rounded-[8px] border p-4 transition-all',
          !enabled
            ? 'border-[rgba(111,209,139,0.4)] bg-[var(--beam-surface-sidebar,#1d1b18)] shadow-sm'
            : 'border-[var(--beam-border-hairline,rgba(242,237,228,0.08))] bg-[var(--beam-surface-elevated,#27241f)] opacity-70'
        )}
      >
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-2">
            <span className="text-[13.5px] font-semibold text-[var(--beam-text-primary,#f2ede4)]">
              Clean Isolated Browser
            </span>
            <span className="rounded border border-[rgba(111,209,139,0.30)] bg-[rgba(111,209,139,0.12)] px-1.5 py-0.5 text-[10px] font-mono font-medium text-[#6FD18B]">
              Safe
            </span>
            <span className="rounded border border-[var(--beam-border-hairline,rgba(242,237,228,0.12))] bg-[rgba(242,237,228,0.04)] px-1.5 py-0.5 text-[10px] font-mono text-[var(--beam-text-muted,#6b6459)]">
              Default
            </span>
          </div>
          <span
            className={cn(
              'text-xs font-mono',
              !enabled ? 'text-[#6FD18B] font-semibold' : 'text-[var(--beam-text-muted,#6b6459)]'
            )}
          >
            {!enabled ? '● Active' : 'Off'}
          </span>
        </div>
        <p className="text-[12px] leading-relaxed text-[var(--beam-text-secondary,#a89f92)] mb-3">
          Beam operates in an ephemeral, completely sandboxed Chromium session with zero saved logins, isolated cookies,
          and no access to your host browser profiles.
        </p>
        <div className="flex items-center justify-between border-t border-[var(--beam-border-hairline,rgba(242,237,228,0.05))] pt-2.5 text-[10.5px] font-mono text-[var(--beam-text-muted,#6b6459)]">
          <span>Boundary: Zero state persisted</span>
          <span>Reversible: Always</span>
        </div>
      </div>

      {/* Choice 2: Managed Snapshot of Real Profile */}
      <div
        className={cn(
          'relative flex flex-col justify-between rounded-[8px] border p-4 transition-all',
          enabled
            ? 'border-[rgba(255,107,94,0.4)] bg-[var(--beam-surface-sidebar,#1d1b18)] shadow-sm'
            : 'border-[var(--beam-border-hairline,rgba(242,237,228,0.08))] bg-[var(--beam-surface-sidebar,#1d1b18)]'
        )}
      >
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-2">
            <span className="text-[13.5px] font-semibold text-[var(--beam-text-primary,#f2ede4)]">{copy.label}</span>
            <span className="rounded border border-[rgba(255,107,94,0.30)] bg-[rgba(255,107,94,0.12)] px-1.5 py-0.5 text-[10px] font-mono font-medium text-[#FF6B5E]">
              Sensitive
            </span>
            <span className="rounded border border-[var(--beam-border-hairline,rgba(242,237,228,0.12))] bg-[rgba(242,237,228,0.04)] px-1.5 py-0.5 text-[10px] font-mono text-[var(--beam-text-muted,#6b6459)]">
              Explicit Consent
            </span>
          </div>
          <Switch
            aria-label={copy.label}
            checked={enabled}
            disabled={busy || !config}
            onCheckedChange={on => void toggle(on)}
          />
        </div>
        <p className="text-[12px] leading-relaxed text-[var(--beam-text-secondary,#a89f92)] mb-3">{copy.description}</p>
        <div className="rounded-[4px] bg-[rgba(0,0,0,0.2)] p-2.5 text-[11px] font-mono text-[var(--beam-text-secondary,#a89f92)] space-y-1 mb-3">
          <div>• Copied: Cookies, authenticated sessions, local preferences</div>
          <div>• Isolation: Managed snapshot; host browser is never touched directly</div>
          <div>• Engine: Packaged Chromium (Chrome, Edge, Brave supported)</div>
        </div>
        <div className="flex items-center justify-between border-t border-[var(--beam-border-hairline,rgba(242,237,228,0.05))] pt-2.5 text-[10.5px] font-mono text-[var(--beam-text-muted,#6b6459)]">
          <span>Target: New sessions</span>
          <span>Snapshot deleted on disable</span>
        </div>
      </div>
    </div>
  )
}
