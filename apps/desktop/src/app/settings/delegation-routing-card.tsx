import { useCallback, useEffect, useState } from 'react'

import { type DelegationRouting, getDelegationRouting, selectDelegationBackend } from '@/beam'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { AlertTriangle, Check, GitFork } from '@/lib/icons'
import { cn } from '@/lib/utils'
import { notify, notifyError } from '@/store/notifications'

import { Pill, SettingsSection } from './primitives'

export function DelegationRoutingCard({ scope }: { scope?: string }) {
  const [routing, setRouting] = useState<DelegationRouting | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)

    try {
      setRouting(await getDelegationRouting(scope))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load delegation routing')
    } finally {
      setLoading(false)
    }
  }, [scope])

  useEffect(() => {
    void load()
  }, [load])

  const choose = async (backend: string) => {
    if (!routing || saving || routing.configured === backend) {
      return
    }

    setSaving(true)

    try {
      await selectDelegationBackend(backend, scope)
      setRouting({ ...routing, blocked_reason: null, configured: backend })
      notify({ kind: 'success', message: `Subagent delegation backend set to ${backend}` })
    } catch (err) {
      notifyError(err, 'Failed to switch delegation backend')
    } finally {
      setSaving(false)
    }
  }

  return (
    <SettingsSection icon={GitFork} title="Subagent Routing">
      <p className="mb-3 text-[length:var(--conversation-caption-font-size)] text-(--ui-text-tertiary)">
        Choose which delegation strategy determines how spawned subagents select their model and profile.
      </p>
      {loading ? (
        <div className="grid gap-1.5">
          <Skeleton className="h-14 rounded-lg" />
        </div>
      ) : error || !routing ? (
        <div className="flex items-center gap-2" role="status">
          <p className="text-xs text-muted-foreground">{error ?? 'Delegation routing unavailable'}</p>
          <Button onClick={() => void load()} size="xs" variant="secondary">
            Retry
          </Button>
        </div>
      ) : (
        <div className="grid gap-1.5" role="radiogroup">
          {routing.blocked_reason && (
            <div className="mb-1 flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
              <span>{routing.blocked_reason}</span>
            </div>
          )}
          {routing.backends.map(option => {
            const active = routing.configured === option.name

            return (
              <button
                aria-checked={active}
                className={cn(
                  'flex w-full items-start justify-between gap-3 rounded-lg border px-3 py-2.5 text-left transition-colors',
                  active
                    ? 'border-(--ui-stroke-primary) bg-(--ui-bg-active)'
                    : 'border-(--ui-stroke-secondary) hover:bg-(--ui-bg-secondary)',
                  !option.available && 'opacity-60'
                )}
                disabled={saving || !option.available}
                key={option.name}
                onClick={() => void choose(option.name)}
                role="radio"
                type="button"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-medium text-(--ui-text-primary)">{option.label}</span>
                    {option.builtin && <Pill tone="muted">Built-in</Pill>}
                    {!option.available && <Pill tone="destructive">Unavailable</Pill>}
                  </div>
                  {option.description && (
                    <p className="mt-0.5 text-[0.7rem] text-(--ui-text-tertiary)">{option.description}</p>
                  )}
                  {!option.available && option.reason && (
                    <p className="mt-0.5 text-[0.7rem] text-destructive">{option.reason}</p>
                  )}
                </div>
                {active && <Check className="mt-0.5 size-4 shrink-0 text-primary" />}
              </button>
            )
          })}
        </div>
      )}
    </SettingsSection>
  )
}
