import { useCallback, useEffect, useRef, useState } from 'react'

import {
  getActionStatus,
  getComputerUseStatus,
  grantComputerUsePermissions,
  runToolsetPostSetup,
  updateComputerUseSettings
} from '@/beam'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle
} from '@/components/ui/dialog'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { useI18n } from '@/i18n'
import { AlertTriangle, Check, ExternalLink, Loader2, RefreshCw, X } from '@/lib/icons'
import { upsertDesktopActionTask } from '@/store/activity'
import { notify, notifyError } from '@/store/notifications'
import type { ActionStatusResponse, ComputerUseStatus } from '@/types/beam'

import { ListRow, Pill, ToggleRow } from './primitives'

interface ComputerUsePanelProps {
  /** Re-read the parent toolset list after a permission/install change so the
   *  "Configured / Needs keys" pill stays in sync. */
  onConfiguredChange?: () => void
}

const PLATFORM_NOTE: Record<string, string> = {
  linux: 'Drives your desktop via the X11/XWayland accessibility stack — no permission prompt.',
  win32: 'First run may trigger a Windows SmartScreen prompt for the cua-driver UIAccess worker — allow it.'
}

function tone(granted: boolean | null) {
  return granted === true ? 'primary' : 'muted'
}

function GrantIcon({ granted }: { granted: boolean | null }) {
  const Icon = granted === true ? Check : granted === false ? X : AlertTriangle

  return <Icon className="size-3" />
}

function PermissionRow({ granted, label, hint }: { granted: boolean | null; label: string; hint: string }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-background/55 p-2.5">
      <div className="min-w-0">
        <span className="text-sm font-medium">{label}</span>
        <p className="mt-0.5 text-[0.7rem] text-muted-foreground">{hint}</p>
      </div>
      <Pill tone={tone(granted)}>
        <GrantIcon granted={granted} />
        {granted === true ? 'Granted' : granted === false ? 'Not granted' : 'Unknown'}
      </Pill>
    </div>
  )
}

export function ComputerUsePanel({ onConfiguredChange }: ComputerUsePanelProps) {
  const { t } = useI18n()
  const [status, setStatus] = useState<ComputerUseStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [granting, setGranting] = useState(false)
  const [installDialogOpen, setInstallDialogOpen] = useState(false)
  const [installing, setInstalling] = useState(false)
  const [installProgress, setInstallProgress] = useState<ActionStatusResponse | null>(null)
  const activeRef = useRef(true)

  const refresh = useCallback(async () => {
    try {
      const res = await getComputerUseStatus()
      setStatus(res)

      // Missing-only install popup: opens automatically when driver is absent
      if (!res.installed && res.platform_supported) {
        setInstallDialogOpen(true)
      } else {
        setInstallDialogOpen(false)
      }
    } catch (err) {
      notifyError(err, 'Could not read Computer Use status')
    } finally {
      setLoading(false)
    }
  }, [])

  // eslint-disable-next-line no-restricted-syntax -- unmount guard, not mirroring a reactive value
  useEffect(() => {
    void refresh()

    return () => {
      activeRef.current = false
    }
  }, [refresh])

  const grant = useCallback(async () => {
    setGranting(true)

    try {
      const started = await grantComputerUsePermissions()

      if (!started.ok) {
        notifyError(new Error('spawn failed'), 'Could not request permissions')

        return
      }

      notify({
        kind: 'info',
        title: 'Approve in System Settings',
        message: 'macOS will show a permission dialog attributed to CuaDriver. Approve it, then return here.'
      })

      for (let attempt = 0; attempt < 150 && activeRef.current; attempt += 1) {
        await new Promise(resolve => window.setTimeout(resolve, 1500))

        if (!activeRef.current) {
          break
        }

        const polled = await getActionStatus(started.name, 200)
        upsertDesktopActionTask(polled)

        if (!polled.running) {
          break
        }
      }

      if (activeRef.current) {
        await refresh()
        onConfiguredChange?.()
      }
    } catch (err) {
      if (activeRef.current) {
        notifyError(err, 'Could not request permissions')
      }
    } finally {
      if (activeRef.current) {
        setGranting(false)
      }
    }
  }, [onConfiguredChange, refresh])

  const installDriver = useCallback(async () => {
    setInstalling(true)
    setInstallProgress(null)

    try {
      const started = await runToolsetPostSetup('computer_use', 'cua_driver')

      if (!started.ok) {
        notifyError(new Error('spawn failed'), 'Could not start driver installation')

        return
      }

      let last: ActionStatusResponse | null = null

      for (let attempt = 0; attempt < 150 && activeRef.current; attempt += 1) {
        await new Promise(resolve => window.setTimeout(resolve, 1200))

        if (!activeRef.current) {
          break
        }

        const polled = await getActionStatus(started.name, 300)
        last = polled
        setInstallProgress(polled)
        upsertDesktopActionTask(polled)

        if (!polled.running) {
          break
        }
      }

      if (activeRef.current) {
        const ok = last?.exit_code === 0

        notify(
          ok
            ? {
                kind: 'success',
                title: 'Driver installed',
                message: 'Computer Use backend installed machine-wide successfully.'
              }
            : {
                kind: 'error',
                title: 'Installation failed',
                message: last?.lines?.slice(-1)[0] || 'Driver installation exited with an error'
              }
        )

        await refresh()
        onConfiguredChange?.()
      }
    } catch (err) {
      if (activeRef.current) {
        notifyError(err, 'Driver installation failed')
      }
    } finally {
      if (activeRef.current) {
        setInstalling(false)
      }
    }
  }, [onConfiguredChange, refresh])

  const handleDeliveryModeChange = useCallback(
    async (mode: 'foreground' | 'background') => {
      if (!status?.settings) {
        return
      }

      setStatus({
        ...status,
        settings: {
          ...status.settings,
          default_delivery_mode: mode
        }
      })

      try {
        const res = await updateComputerUseSettings({ default_delivery_mode: mode })

        if (res.ok && activeRef.current) {
          setStatus(prev => (prev ? { ...prev, settings: res.settings } : prev))
        }
      } catch (err) {
        notifyError(err, 'Could not update delivery mode')
        void refresh()
      }
    },
    [refresh, status]
  )

  const handleHudAutoOpenChange = useCallback(
    async (enabled: boolean) => {
      if (!status?.settings) {
        return
      }

      setStatus({
        ...status,
        settings: {
          ...status.settings,
          hud_auto_open: enabled
        }
      })

      try {
        const res = await updateComputerUseSettings({ hud_auto_open: enabled })

        if (res.ok && activeRef.current) {
          setStatus(prev => (prev ? { ...prev, settings: res.settings } : prev))
        }
      } catch (err) {
        notifyError(err, 'Could not update HUD auto-open')
        void refresh()
      }
    },
    [refresh, status]
  )

  const handleVerifyAfterActionsChange = useCallback(
    async (enabled: boolean) => {
      if (!status?.settings) {
        return
      }

      setStatus({
        ...status,
        settings: {
          ...status.settings,
          verify_after_actions: enabled
        }
      })

      try {
        const res = await updateComputerUseSettings({ verify_after_actions: enabled })

        if (res.ok && activeRef.current) {
          setStatus(prev => (prev ? { ...prev, settings: res.settings } : prev))
        }
      } catch (err) {
        notifyError(err, 'Could not update verification setting')
        void refresh()
      }
    },
    [refresh, status]
  )

  const handleAuditJournalChange = useCallback(
    async (enabled: boolean) => {
      if (!status?.settings) {
        return
      }

      setStatus({
        ...status,
        settings: {
          ...status.settings,
          audit_journal: enabled
        }
      })

      try {
        const res = await updateComputerUseSettings({ audit_journal: enabled })

        if (res.ok && activeRef.current) {
          setStatus(prev => (prev ? { ...prev, settings: res.settings } : prev))
        }
      } catch (err) {
        notifyError(err, 'Could not update audit journal setting')
        void refresh()
      }
    },
    [refresh, status]
  )

  const handleBcieExecChange = useCallback(
    async (enabled: boolean) => {
      if (!status?.settings) {
        return
      }

      setStatus({
        ...status,
        settings: {
          ...status.settings,
          bcie_exec_enabled: enabled
        }
      })

      try {
        const res = await updateComputerUseSettings({ bcie_exec_enabled: enabled })

        if (res.ok && activeRef.current) {
          setStatus(prev => (prev ? { ...prev, settings: res.settings } : prev))
        }
      } catch (err) {
        notifyError(err, 'Could not update script execution setting')
        void refresh()
      }
    },
    [refresh, status]
  )

  if (loading) {
    return (
      <div className="flex items-center gap-2 px-1 text-xs text-muted-foreground">
        <Loader2 className="size-3.5 animate-spin" />
        Checking Computer Use status…
      </div>
    )
  }

  if (!status) {
    return null
  }

  if (!status.platform_supported) {
    return (
      <p className="px-1 text-xs text-muted-foreground">
        Computer Use isn&apos;t supported on this platform ({status.platform}).
      </p>
    )
  }

  const failingChecks = status.checks.filter(c => c.status !== 'ok')
  const deliveryMode = (status.settings?.default_delivery_mode as 'foreground' | 'background') || 'foreground'
  const hudAutoOpen = status.settings?.hud_auto_open ?? true

  return (
    <div className="grid gap-3">
      {/* Missing-only Install Dialog — transient, only appears if driver is absent */}
      {!status.installed && (
        <Dialog onOpenChange={open => !installing && setInstallDialogOpen(open)} open={installDialogOpen}>
          <DialogContent className="sm:max-w-md">
            <DialogHeader>
              <DialogTitle>{t.settings.computerUse.installDialogTitle}</DialogTitle>
              <DialogDescription>{t.settings.computerUse.installDialogMessage}</DialogDescription>
            </DialogHeader>

            <div className="my-2 space-y-3 text-xs text-muted-foreground">
              <p>{PLATFORM_NOTE[status.platform] ?? ''}</p>
              {status.install_scope && (
                <div className="flex items-center gap-1.5 font-mono text-[11px] text-foreground/80">
                  <span>Scope:</span>
                  <Pill tone="muted">{status.install_scope}</Pill>
                </div>
              )}
              {installing && (
                <div className="flex items-center gap-2 rounded-md bg-muted/40 p-2.5 text-xs text-foreground">
                  <Loader2 className="size-4 animate-spin text-primary" />
                  <span>
                    {installProgress?.lines?.length
                      ? installProgress.lines.slice(-1)[0]
                      : t.settings.computerUse.installingAction}
                  </span>
                </div>
              )}
            </div>

            <DialogFooter className="gap-2 sm:justify-end">
              <Button
                disabled={installing}
                onClick={() => setInstallDialogOpen(false)}
                size="sm"
                variant="outline"
              >
                Close
              </Button>
              <Button disabled={installing} onClick={() => void installDriver()} size="sm">
                {installing ? (
                  <>
                    <Loader2 className="mr-1.5 size-3.5 animate-spin" />
                    {t.settings.computerUse.installingAction}
                  </>
                ) : (
                  t.settings.computerUse.installAction
                )}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}

      {/* Header and Version */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-1">
        <div className="min-w-0">
          {status.can_grant ? (
            <p className="text-[0.72rem] text-muted-foreground">
              Grants attach to CuaDriver&apos;s own identity (com.trycua.driver), not Beam — so the dialog is
              attributed to the process that drives your Mac.
            </p>
          ) : (
            <p className="text-[0.72rem] text-muted-foreground">{PLATFORM_NOTE[status.platform] ?? ''}</p>
          )}
          {status.version && <p className="text-[0.68rem] text-muted-foreground/80">{status.version}</p>}
        </div>
        <Button onClick={() => void refresh()} size="sm" variant="text">
          <RefreshCw className="size-3.5" />
          Recheck
        </Button>
      </div>

      {/* Settings Controls: Delivery Mode & HUD Auto-Open */}
      <div className="grid gap-1 rounded-lg border border-border/50 bg-background/40 p-2">
        <ListRow
          action={
            <SegmentedControl<'foreground' | 'background'>
              onChange={handleDeliveryModeChange}
              options={[
                { id: 'foreground', label: t.settings.computerUse.deliveryModeForeground },
                { id: 'background', label: t.settings.computerUse.deliveryModeBackground }
              ]}
              value={deliveryMode}
            />
          }
          description={t.settings.computerUse.deliveryModeHint}
          title={t.settings.computerUse.deliveryMode}
        />

        <ToggleRow
          checked={hudAutoOpen}
          description={t.settings.computerUse.hudAutoOpenHint}
          label={t.settings.computerUse.hudAutoOpen}
          onChange={handleHudAutoOpenChange}
        />

        <ToggleRow
          checked={status.settings?.verify_after_actions ?? true}
          description="Verifies DOM/AX mutations and visual side-effects after each action before progressing."
          label="5-Tier Verification Engine"
          onChange={handleVerifyAfterActionsChange}
        />

        <ToggleRow
          checked={status.settings?.audit_journal ?? true}
          description="Records immutable action history and evidence in SQLite WAL mode for crash recovery."
          label="Durable Audit Journal"
          onChange={handleAuditJournalChange}
        />

        <ToggleRow
          checked={status.settings?.bcie_exec_enabled ?? true}
          description="Allows bounded Python-syntax computer_exec scripts to batch actions with zero round-trip lag."
          label="BCIE Scripting (computer_exec)"
          onChange={handleBcieExecChange}
        />
      </div>

      {/* Platform Permissions or Driver Health */}
      {status.can_grant ? (
        <>
          <PermissionRow
            granted={status.accessibility}
            hint="Lets cua-driver post clicks, keystrokes, and read the accessibility tree."
            label={t.settings.computerUse.accessibility}
          />
          <PermissionRow
            granted={status.screen_recording}
            hint="Lets cua-driver capture screenshots of app windows."
            label={t.settings.computerUse.screenRecording}
          />
        </>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-background/55 p-2.5">
          <span className="text-sm font-medium">{t.settings.computerUse.driverHealth}</span>
          <Pill tone={tone(status.ready)}>
            <GrantIcon granted={status.ready} />
            {status.ready === true ? 'Ready' : status.ready === false ? 'Not ready' : 'Unknown'}
          </Pill>
        </div>
      )}

      {failingChecks.map(c => (
        <p className="px-1 text-[0.7rem] text-muted-foreground" key={c.label}>
          <AlertTriangle className="mr-1 inline size-3" />
          {c.label}: {c.message}
        </p>
      ))}

      {status.error && (
        <p className="px-1 text-[0.7rem] text-muted-foreground">
          <AlertTriangle className="mr-1 inline size-3" />
          {status.error}
        </p>
      )}

      {status.ready ? (
        <div className="flex items-center gap-1.5 px-1 text-xs text-muted-foreground">
          <Check className="size-3.5 text-primary" />
          Computer Use is ready. Ask the agent to capture an app and click around.
        </div>
      ) : (
        status.can_grant && (
          <Button disabled={granting} onClick={() => void grant()} size="sm">
            {granting ? <Loader2 className="size-3.5 animate-spin" /> : <ExternalLink className="size-3.5" />}
            {granting ? 'Waiting for approval…' : 'Grant permissions'}
          </Button>
        )
      )}
    </div>
  )
}
