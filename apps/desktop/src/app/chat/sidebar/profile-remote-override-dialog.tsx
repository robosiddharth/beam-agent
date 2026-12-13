import { useStore } from '@nanostores/react'
import { useEffect, useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { useI18n } from '@/i18n'
import { isSubmitEnter } from '@/lib/ime'
import { notify, notifyError } from '@/store/notifications'
import {
  $remoteOverrideDialogProfile,
  closeRemoteOverrideDialog,
  refreshProfileRemoteOverrides
} from '@/store/profile-remote-override'

// "Connect this profile to an SSH host…" — the profile-rail affordance for
// the per-profile SSH override (connection.json `profiles.<name>`).

interface LoadedScope {
  hasOverride: boolean
}

export function ProfileRemoteOverrideDialog({ profileNames }: { profileNames: string[] }) {
  const { t } = useI18n()
  const p = t.profiles.remoteOverride
  const g = t.settings.gateway
  const profile = useStore($remoteOverrideDialogProfile)
  const open = profile !== null

  const [loaded, setLoaded] = useState<LoadedScope | null>(null)
  const [sshHost, setSshHost] = useState('')
  const [sshKeyPath, setSshKeyPath] = useState('')
  const [sshRemoteProfile, setSshRemoteProfile] = useState('')
  const [confirming, setConfirming] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<null | string>(null)
  const [collision, setCollision] = useState<null | string>(null)
  const hostRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!profile) {
      return
    }

    let cancelled = false
    setLoaded(null)
    setSshHost('')
    setSshKeyPath('')
    setSshRemoteProfile('')
    setConfirming(false)
    setSaving(false)
    setError(null)
    setCollision(null)

    window.beamDesktop
      ?.getConnectionConfig?.(profile)
      .then(config => {
        if (cancelled) {
          return
        }

        const hasOverride = config.mode === 'ssh' && Boolean(config.sshHost)
        const composite = hasOverride
          ? `${config.sshUser ? `${config.sshUser}@` : ''}${config.sshHost}${config.sshPort ? `:${config.sshPort}` : ''}`
          : ''
        setLoaded({ hasOverride })
        setSshHost(composite)
        setSshKeyPath(hasOverride ? config.sshKeyPath || '' : '')
        setSshRemoteProfile(hasOverride ? config.sshRemoteProfile || '' : '')
        window.setTimeout(() => hostRef.current?.focus(), 0)
      })
      .catch(err => !cancelled && setError(err instanceof Error ? err.message : String(err)))

    window.beamDesktop?.connections
      ?.list()
      .then(registry => {
        if (cancelled) {
          return
        }

        const lowered = profile.trim().toLowerCase()
        const match = registry.connections.find(
          connection => connection.id.toLowerCase() === lowered || connection.label.trim().toLowerCase() === lowered
        )

        setCollision(match ? match.label : null)
      })
      .catch(() => undefined)

    return () => void (cancelled = true)
  }, [profile])

  const close = () => {
    if (!saving) {
      closeRemoteOverrideDialog()
    }
  }

  const trimmedHost = sshHost.trim()
  const canSubmit = Boolean(loaded) && Boolean(trimmedHost) && !saving

  const performSave = async () => {
    if (!profile) {
      return
    }

    setSaving(true)
    setError(null)

    try {
      await window.beamDesktop.applyConnectionConfig({
        mode: 'ssh',
        profile,
        sshHost: trimmedHost,
        sshKeyPath: sshKeyPath.trim() || undefined,
        sshRemoteProfile: sshRemoteProfile.trim() || undefined
      })

      notify({
        kind: 'success',
        title: p.savedTitle,
        message: p.savedMessage(profile, trimmedHost)
      })
      await refreshProfileRemoteOverrides(profileNames)
      closeRemoteOverrideDialog()
    } catch (err) {
      setConfirming(false)
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setSaving(false)
    }
  }

  const submit = () => {
    if (!canSubmit) {
      return
    }

    if (!loaded?.hasOverride && !confirming) {
      setConfirming(true)

      return
    }

    void performSave()
  }

  const removeOverride = async () => {
    if (!profile) {
      return
    }

    setSaving(true)
    setError(null)

    try {
      await window.beamDesktop.applyConnectionConfig({ mode: 'local', profile })
      notify({ kind: 'success', title: p.removedTitle, message: p.removedMessage(profile) })
      await refreshProfileRemoteOverrides(profileNames)
      closeRemoteOverrideDialog()
    } catch (err) {
      notifyError(err, p.removeFailed)
      setSaving(false)
    }
  }

  if (!open) {
    return null
  }

  return (
    <Dialog onOpenChange={next => !next && close()} open={open}>
      <DialogContent className="max-w-md">
        {confirming ? (
          <>
            <DialogHeader>
              <DialogTitle>{p.confirmTitle}</DialogTitle>
              <DialogDescription>{p.confirmNote(profile ?? '', trimmedHost)}</DialogDescription>
            </DialogHeader>
            {error && <p className="text-xs text-destructive">{error}</p>}
            <DialogFooter>
              <Button disabled={saving} onClick={() => setConfirming(false)} type="button" variant="ghost">
                {p.confirmBack}
              </Button>
              <Button disabled={saving} onClick={() => void performSave()} type="button">
                {saving ? p.connecting : p.connect}
              </Button>
            </DialogFooter>
          </>
        ) : (
          <>
            <DialogHeader>
              <DialogTitle>{p.title(profile ?? '')}</DialogTitle>
              <DialogDescription>{p.description}</DialogDescription>
            </DialogHeader>

            <div className="flex flex-col gap-3">
              <label className="flex flex-col gap-1 text-xs">
                <span className="text-(--ui-text-secondary)">{g.sshHostTitle}</span>
                <Input
                  autoCorrect="off"
                  onChange={event => setSshHost(event.target.value)}
                  onKeyDown={event => isSubmitEnter(event) && submit()}
                  placeholder={g.sshHostPlaceholder}
                  ref={hostRef}
                  spellCheck={false}
                  value={sshHost}
                />
              </label>

              <label className="flex flex-col gap-1 text-xs">
                <span className="text-(--ui-text-secondary)">{g.sshKeyPathTitle}</span>
                <Input
                  autoCorrect="off"
                  onChange={event => setSshKeyPath(event.target.value)}
                  onKeyDown={event => isSubmitEnter(event) && submit()}
                  placeholder={g.sshKeyPathPlaceholder}
                  spellCheck={false}
                  value={sshKeyPath}
                />
              </label>

              <label className="flex flex-col gap-1 text-xs">
                <span className="text-(--ui-text-secondary)">{g.sshRemoteProfileTitle}</span>
                <Input
                  autoCorrect="off"
                  onChange={event => setSshRemoteProfile(event.target.value)}
                  onKeyDown={event => isSubmitEnter(event) && submit()}
                  placeholder={g.sshRemoteProfilePlaceholder}
                  spellCheck={false}
                  value={sshRemoteProfile}
                />
              </label>

              {collision && <p className="text-xs text-(--ui-text-secondary)">{p.collisionWarning(collision)}</p>}
              {error && <p className="text-xs text-destructive">{error}</p>}
            </div>

            <DialogFooter>
              {loaded?.hasOverride && (
                <Button
                  className="mr-auto"
                  disabled={saving}
                  onClick={() => void removeOverride()}
                  type="button"
                  variant="ghost"
                >
                  {p.disconnect}
                </Button>
              )}
              <Button disabled={saving} onClick={close} type="button" variant="ghost">
                {t.common.cancel}
              </Button>
              <Button disabled={!canSubmit} onClick={submit} type="button">
                {saving ? p.connecting : p.connect}
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}
