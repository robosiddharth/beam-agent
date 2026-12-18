import { useStore } from '@nanostores/react'
import { useEffect, useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Tip } from '@/components/ui/tooltip'
import type { DesktopConnectionConfigInput } from '@/global'
import { useI18n } from '@/i18n'
import { Check, FileText, Globe, HelpCircle, Loader2, Monitor, Terminal } from '@/lib/icons'
import { selectableCardClass } from '@/lib/selectable-card'
import { cn } from '@/lib/utils'
import { $connectionsRegistry, refreshConnectionsRegistry } from '@/store/connections'
import { managedUpdatesSupported } from '@/store/managed-updates'
import { notify, notifyError } from '@/store/notifications'

import { ConnectionsRegistrySection } from './connections-registry'
import { CONTROL_TEXT } from './constants'
import { ManagedUpdatesSection } from './managed-updates-section'
import { EmptyState, ListRow, SettingsContent, SettingsSkeleton, ToggleRow } from './primitives'
import { SETTING_IDS, settingElementId } from './settings-manifest'
import { enrichSelectedSshHost, selectSshHost } from './ssh-host-selection'
import { useSettingDeepLink } from './use-setting-deep-link'

type Mode = 'local' | 'ssh'

export interface GatewaySettingsState {
  mode: Mode
  sshHost: string
  sshUser: string
  sshPort: number | null
  sshKeyPath: string
  sshRemoteBeamPath: string
  sshRemoteProfile: string
}

const SSH_HOST_CUSTOM = '__custom__'

const EMPTY_STATE: GatewaySettingsState = {
  mode: 'local',
  sshHost: '',
  sshUser: '',
  sshPort: null,
  sshKeyPath: '',
  sshRemoteBeamPath: '',
  sshRemoteProfile: ''
}

export function normalizeGatewaySettingsState(
  config: Partial<GatewaySettingsState> | null | undefined
): GatewaySettingsState {
  if (!config || typeof config !== 'object') {
    return { ...EMPTY_STATE }
  }

  const defined = Object.fromEntries(Object.entries(config).filter(([, value]) => value != null))
  const mode: Mode = defined.mode === 'ssh' ? 'ssh' : 'local'

  return { ...EMPTY_STATE, ...defined, mode }
}

function ModeCard({
  active,
  description,
  disabled,
  hint,
  icon: Icon,
  onSelect,
  title
}: {
  active: boolean
  description: string
  disabled?: boolean
  hint?: string
  icon: typeof Monitor
  onSelect: () => void
  title: string
}) {
  return (
    <button
      className={cn(
        'flex h-full min-h-0 w-full flex-col p-3 text-left disabled:cursor-not-allowed disabled:opacity-50',
        selectableCardClass({ active, prominent: true })
      )}
      disabled={disabled}
      onClick={onSelect}
      type="button"
    >
      <div className="flex items-center gap-1.5">
        <Icon className="size-3.5 shrink-0 text-muted-foreground" />
        <span className="min-w-0 text-[length:var(--conversation-text-font-size)] font-medium">{title}</span>
        {hint ? (
          <Tip label={hint}>
            <span
              className="grid size-3.5 shrink-0 cursor-help place-items-center text-(--ui-text-tertiary) hover:text-(--ui-text-secondary)"
              onClick={event => event.stopPropagation()}
            >
              <HelpCircle className="size-3.5" />
            </span>
          </Tip>
        ) : null}
        {active ? <Check className="ml-auto size-3.5 shrink-0 text-primary" /> : null}
      </div>
      <p className="mt-1.5 flex-1 text-[length:var(--conversation-caption-font-size)] leading-(--conversation-caption-line-height) text-(--ui-text-tertiary)">
        {description}
      </p>
    </button>
  )
}

interface GatewaySettingsProps {
  embedded?: boolean
  subpage?: string
}

export function GatewaySettings({ embedded = false, subpage }: GatewaySettingsProps = {}) {
  useSettingDeepLink('gateway', page => subpage === undefined || page === subpage)

  // Recovery always keeps the complete connection form, regardless of a
  // settings destination. Other tasks never mount that form or its probes.
  if (!embedded && subpage === 'devices') {
    return (
      <SettingsContent>
        <ConnectionsRegistrySection />
      </SettingsContent>
    )
  }

  if (!embedded && subpage === 'managed-updates') {
    return <GatewayManagedUpdates />
  }

  return <GatewayConnectionSettings embedded={embedded} standalone={subpage !== undefined} />
}

function GatewayManagedUpdates() {
  const { t } = useI18n()
  const registry = useStore($connectionsRegistry)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const supported = managedUpdatesSupported()

  useEffect(() => {
    if (!supported) {
      return
    }

    let active = true
    void refreshConnectionsRegistry()
      .catch(() => {
        if (active) {
          setFailed(true)
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [supported])

  if (supported && loading) {
    return <SettingsSkeleton sections={[{ heading: true, rows: 3 }]} />
  }

  const hasSsh = registry?.connections.some(connection => connection.kind === 'ssh')

  return (
    <SettingsContent>
      {supported && !failed && hasSsh ? (
        <ManagedUpdatesSection />
      ) : (
        <EmptyState
          description={
            !supported
              ? t.settings.subpages.gatewayManagedUpdatesUnavailable
              : failed
                ? t.settings.gateway.failedLoad
                : t.settings.subpages.gatewayManagedUpdatesEmpty
          }
          title={t.settings.managedUpdates.title}
        />
      )}
    </SettingsContent>
  )
}

// `embedded` trims the page chrome for reuse inside the boot-failure recovery
// card: the outer title/intro, the "Save for next restart" action, and the
// Diagnostics row are redundant there (the card owns its header + a single
// reconnect action), so only the connection controls render.
function GatewayConnectionSettings({ embedded, standalone }: { embedded: boolean; standalone: boolean }) {
  const { t } = useI18n()
  const g = t.settings.gateway
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [state, setState] = useState<GatewaySettingsState>(EMPTY_STATE)

  const [lastTest, setLastTest] = useState<null | string>(null)
  const [sshHostSuggestions, setSshHostSuggestions] = useState<string[]>([])
  const [sshCustomHost, setSshCustomHost] = useState(false)
  const sshResolveSeq = useRef(0)
  const sshTestSeq = useRef(0)
  const saveSeq = useRef(0)
  const saveOwner = useRef<number | null>(null)

  useEffect(() => {
    void refreshConnectionsRegistry().catch(err => notifyError(err, g.failedLoad))
  }, [g.failedLoad])

  // Opt-in OS-keychain encryption for stored gateway secrets. Read lazily via
  // IPC (never touches the keychain); flipping it re-encodes stored secrets
  // in the main process and can legitimately prompt for keychain access.
  const [keychainEncryption, setKeychainEncryptionState] = useState(false)
  const [keychainEncryptionBusy, setKeychainEncryptionBusy] = useState(false)

  useEffect(() => {
    let cancelled = false

    void window.beamDesktop
      ?.getSecretStorageEncryption?.()
      .then(res => {
        if (!cancelled && res) {
          setKeychainEncryptionState(res.on === true)
        }
      })
      .catch(() => {})

    return () => {
      cancelled = true
    }
  }, [])

  const setKeychainEncryption = async (on: boolean) => {
    setKeychainEncryptionBusy(true)
    // Optimistic paint; the IPC result (or a failure rollback) gets the last word.
    setKeychainEncryptionState(on)

    try {
      const res = await window.beamDesktop.setSecretStorageEncryption(on)

      setKeychainEncryptionState(res?.on === true)
    } catch (err) {
      setKeychainEncryptionState(!on)
      notifyError(err, g.keychainEncryptionFailed)
    } finally {
      setKeychainEncryptionBusy(false)
    }
  }

  const acceptSavedConfig = (config: Partial<GatewaySettingsState>): void => {
    setState(normalizeGatewaySettingsState(config))
  }

  useEffect(() => {
    let cancelled = false
    const desktop = window.beamDesktop

    if (!desktop?.getConnectionConfig) {
      setLoading(false)

      return () => void (cancelled = true)
    }

    setLoading(true)

    desktop
      .getConnectionConfig(null)
      .then(config => {
        if (cancelled) {
          return
        }

        acceptSavedConfig(config)
      })
      .catch(err => notifyError(err, g.failedLoad))
      .finally(() => {
        if (!cancelled) {
          setLoading(false)
        }
      })

    return () => void (cancelled = true)
  // eslint-disable-next-line react-hooks/exhaustive-deps -- load once on mount; copy is stable
  }, [])

  useEffect(() => {
    // One-directional: a saved host that isn't in the suggestions must render
    // the free-text input (rehydration). Never force custom OFF here — that
    // instantly snapped the just-clicked-Custom (empty-host) input back to the
    // dropdown, making a raw-IP host impossible to type. The way back to the
    // dropdown is the input's onBlur (empty host + suggestions).
    if (state.sshHost && !sshHostSuggestions.includes(state.sshHost)) {
      setSshCustomHost(true)
    }
  }, [state.sshHost, sshHostSuggestions])

  useEffect(() => {
    if (state.mode !== 'ssh' || !window.beamDesktop?.sshConfigHosts) {
      return
    }

    let cancelled = false
    void window.beamDesktop
      .sshConfigHosts()
      .then(result => {
        if (!cancelled) {
          setSshHostSuggestions(result.hosts)
        }
      })
      .catch(() => {
        if (!cancelled) {
          setSshHostSuggestions([])
        }
      })

    return () => void (cancelled = true)
  }, [state.mode])

  // eslint-disable-next-line no-restricted-syntax -- monotonic request-sequence counters, not an atom mirror
  useEffect(() => {
    sshTestSeq.current += 1
    saveSeq.current += 1
    setLastTest(null)
  }, [
    state.mode,
    state.sshHost,
    state.sshUser,
    state.sshPort,
    state.sshKeyPath,
    state.sshRemoteBeamPath,
    state.sshRemoteProfile
  ])

  const payload = (): DesktopConnectionConfigInput => ({
    mode: state.mode,
    sshHost: state.sshHost.trim(),
    // Send an explicit '' for cleared fields. Main merges with `??`, so
    // `undefined` means "inherit the saved value" and a cleared Identity
    // file (or User) could never be removed once saved: the form kept
    // refilling the stale path, and the stale key path made the v1 SSH
    // route's identity differ from the registered gateway's, leaving
    // the window unscoped.
    sshUser: state.sshUser.trim(),
    sshPort: state.sshPort,
    sshKeyPath: state.sshKeyPath.trim(),
    sshRemoteBeamPath: state.sshRemoteBeamPath.trim(),
    // A blank clears an existing remote-profile mapping.
    sshRemoteProfile: state.sshRemoteProfile.trim()
  })

  const save = async (apply: boolean): Promise<void> => {
    const seq = ++saveSeq.current
    saveOwner.current = seq
    setSaving(true)

    try {
      const next = apply
        ? await window.beamDesktop.applyConnectionConfig(payload())
        : await window.beamDesktop.saveConnectionConfig(payload())

      if (seq !== saveSeq.current) {
        return
      }

      acceptSavedConfig(next)
      notify({
        kind: 'success',
        title: apply ? g.restartingTitle : g.savedTitle,
        message: apply ? g.restartingMessage : g.savedMessage
      })
    } catch (err) {
      if (seq !== saveSeq.current) {
        return
      }

      const sshError = err && typeof err === 'object' && 'sshError' in err ? String(err.sshError) : ''

      const errors = {
        'auth-failed': g.sshErrAuth,
        'beam-not-found': g.sshErrNotInstalled,
        'host-key-changed': g.sshErrHostKey,
        'interactive-auth': g.sshErrInteractiveAuth,
        timeout: g.sshErrTimeout,
        unreachable: g.sshErrUnreachable,
        'unsupported-platform': g.sshErrPlatform,
        'update-required': g.sshErrUpdateRequired
      }

      if (state.mode === 'ssh' && sshError) {
        notify({
          kind: 'error',
          title: apply ? g.applyFailed : g.saveFailed,
          message: (errors as Record<string, string>)[sshError] || g.sshErrUnknown
        })
      } else {
        notifyError(err, apply ? g.applyFailed : g.saveFailed)
      }
    } finally {
      // A stale response cannot replace the draft, but its request must release busy state.
      if (seq === saveOwner.current) {
        saveOwner.current = null
        setSaving(false)
      }
    }
  }

  const resolveSshHost = async (host: string) => {
    if (!host || !window.beamDesktop?.sshResolveHost) {
      return
    }

    const seq = ++sshResolveSeq.current

    try {
      const resolved = await window.beamDesktop.sshResolveHost(host)

      if (seq !== sshResolveSeq.current) {
        return
      }

      setState(current => enrichSelectedSshHost(current, host, resolved))
    } catch {
      return
    }
  }

  const selectHost = (value: string) => {
    if (value === SSH_HOST_CUSTOM) {
      setSshCustomHost(true)
      setState(current => selectSshHost(current, ''))

      return
    }

    setSshCustomHost(false)
    setState(current => selectSshHost(current, value))
    void resolveSshHost(value)
  }

  const testSsh = async () => {
    const seq = ++sshTestSeq.current

    if (!state.sshHost.trim()) {
      notify({ kind: 'warning', title: g.incompleteTitle, message: g.sshIncompleteHost })

      return
    }

    setTesting(true)
    setLastTest(null)

    try {
      const result = await window.beamDesktop.testConnectionConfig(payload())

      if (seq !== sshTestSeq.current) {
        return
      }

      if (!result.reachable) {
        const errors = {
          'auth-failed': g.sshErrAuth,
          'beam-not-found': g.sshErrNotInstalled,
          'host-key-changed': g.sshErrHostKey,
          'interactive-auth': g.sshErrInteractiveAuth,
          timeout: g.sshErrTimeout,
          unreachable: g.sshErrUnreachable,
          'unsupported-platform': g.sshErrPlatform,
          'update-required': g.sshErrUpdateRequired,
          unknown: g.sshErrUnknown
        }

        throw new Error(errors[result.sshError || 'unknown'] || result.error || g.sshErrUnknown)
      }

      const message = g.sshReachable(result.host || state.sshHost, result.remotePlatform || '?')
      setLastTest(message)
      notify({ kind: 'success', title: g.reachableTitle, message })
    } catch (err) {
      if (seq === sshTestSeq.current) {
        notifyError(err, g.testFailed)
      }
    } finally {
      if (seq === sshTestSeq.current) {
        setTesting(false)
      }
    }
  }

  if (loading) {
    return (
      <SettingsSkeleton
        sections={[
          { heading: true, rows: 3 },
          { heading: true, rows: 3 }
        ]}
      />
    )
  }

  if (!window.beamDesktop?.getConnectionConfig) {
    return <EmptyState description={g.unavailableDesc} title={g.unavailableTitle} />
  }

  return (
    <SettingsContent bare={embedded}>
      {embedded || standalone ? null : (
        <div className="mb-5">
          <div className="flex items-center gap-2 text-[length:var(--conversation-text-font-size)] font-medium">
            <Globe className="size-4 text-muted-foreground" />
            {g.title}
          </div>
          <p className="mt-2 max-w-2xl text-[length:var(--conversation-caption-font-size)] leading-(--conversation-caption-line-height) text-(--ui-text-tertiary)">
            {g.intro}
          </p>
        </div>
      )}

      <div className="mb-5 grid gap-2" id={settingElementId(SETTING_IDS.gateway.connectionMode)}>
        <div className="text-[length:var(--conversation-caption-font-size)] font-medium text-(--ui-text-secondary)">
          {g.modeTitle}
        </div>
        <div className="grid auto-rows-fr grid-cols-1 gap-2 sm:grid-cols-2">
          <ModeCard
            active={state.mode === 'local'}
            description={g.localDesc}
            icon={Monitor}
            onSelect={() => setState(current => ({ ...current, mode: 'local' }))}
            title={g.localTitle}
          />
          <ModeCard
            active={state.mode === 'ssh'}
            description={g.sshDesc}
            hint={g.sshTrustHint}
            icon={Terminal}
            onSelect={() => setState(current => ({ ...current, mode: 'ssh' }))}
            title={g.sshTitle}
          />
        </div>
      </div>

      {state.mode === 'ssh' ? (
        <div className="mt-5 grid gap-1">
          {sshHostSuggestions.length > 0 && !sshCustomHost ? (
            <ListRow
              action={
                <Select
                  onValueChange={selectHost}
                  // Only report an actual host here. Leaving the value at the
                  // empty string shows the placeholder; using SSH_HOST_CUSTOM
                  // while the dropdown is still rendered would make the FIRST
                  // "Custom" click a no-op (Radix suppresses onValueChange when
                  // a controlled value doesn't change), so the custom-host
                  // input would never mount without a round-trip through
                  // another option.
                  value={sshHostSuggestions.includes(state.sshHost) ? state.sshHost : ''}
                >
                  <SelectTrigger className={cn('h-8', CONTROL_TEXT)}>
                    <SelectValue placeholder={g.sshHostPick} />
                  </SelectTrigger>
                  <SelectContent>
                    {sshHostSuggestions.map(host => (
                      <SelectItem key={host} value={host}>
                        {host}
                      </SelectItem>
                    ))}
                    <SelectItem value={SSH_HOST_CUSTOM}>{g.sshHostCustom}</SelectItem>
                  </SelectContent>
                </Select>
              }
              description={g.sshHostPickDesc}
              title={g.sshHostPickTitle}
            />
          ) : (
            <ListRow
              action={
                <Input
                  autoFocus={sshCustomHost}
                  className={cn('h-8', CONTROL_TEXT)}
                  onBlur={() => {
                    // Empty host on blur with suggestions available = the user backed
                    // out of Custom; return to the dropdown.
                    if (!state.sshHost.trim() && sshHostSuggestions.length > 0) {
                      setSshCustomHost(false)

                      return
                    }

                    void resolveSshHost(state.sshHost)
                  }}
                  onChange={event => setState(current => selectSshHost(current, event.target.value))}
                  value={state.sshHost}
                />
              }
              description={g.sshHostDesc}
              title={g.sshHostTitle}
            />
          )}
          <ListRow
            action={
              <Input
                className={cn('h-8', CONTROL_TEXT)}
                onChange={event => setState(current => ({ ...current, sshUser: event.target.value }))}
                placeholder={g.sshUserPlaceholder}
                value={state.sshUser}
              />
            }
            description={g.sshUserDesc}
            title={g.sshUserTitle}
          />
          <ListRow
            action={
              <Input
                className={cn('h-8', CONTROL_TEXT)}
                inputMode="numeric"
                onChange={event =>
                  setState(current => ({ ...current, sshPort: event.target.value ? Number(event.target.value) : null }))
                }
                placeholder="22"
                value={state.sshPort ?? ''}
              />
            }
            description={g.sshPortDesc}
            title={g.sshPortTitle}
          />
          <ListRow
            action={
              <Input
                className={cn('h-8 font-mono', CONTROL_TEXT)}
                onChange={event => setState(current => ({ ...current, sshKeyPath: event.target.value }))}
                value={state.sshKeyPath}
              />
            }
            description={g.sshKeyDesc}
            title={g.sshKeyTitle}
          />
          <ListRow
            action={
              <Input
                className={cn('h-8 font-mono', CONTROL_TEXT)}
                onChange={event => setState(current => ({ ...current, sshRemoteBeamPath: event.target.value }))}
                placeholder={g.sshBeamPathPlaceholder}
                value={state.sshRemoteBeamPath}
              />
            }
            description={g.sshBeamPathDesc}
            title={g.sshBeamPathTitle}
          />
        </div>
      ) : null}

      {lastTest ? <div className="mt-4 text-xs text-primary">{lastTest}</div> : null}

      <div className="mt-6 flex flex-wrap items-center justify-end gap-4">
        {state.mode === 'ssh' ? (
          <Button
            className="mr-auto"
            disabled={testing || !state.sshHost.trim()}
            onClick={() => void testSsh()}
            size="sm"
            variant="text"
          >
            {testing ? <Loader2 className="animate-spin" /> : null}
            {g.sshTestConnection}
          </Button>
        ) : null}
        {embedded ? null : (
          <Button
            disabled={saving}
            onClick={() => void save(false)}
            size="sm"
            variant="textStrong"
          >
            {g.saveForRestart}
          </Button>
        )}
        <Button disabled={saving} onClick={() => void save(true)} size="sm">
          {saving ? <Loader2 className="animate-spin" /> : null}
          {g.saveAndReconnect}
        </Button>
      </div>

      {embedded ? null : (
        <div className="mt-6 grid gap-1">
          <ToggleRow
            checked={keychainEncryption}
            description={g.keychainEncryptionDesc}
            disabled={keychainEncryptionBusy}
            id={settingElementId(SETTING_IDS.gateway.keychainEncryption)}
            label={g.keychainEncryptionTitle}
            onChange={on => void setKeychainEncryption(on)}
          />
          <ListRow
            action={
              <Button onClick={() => void window.beamDesktop?.revealLogs()} size="sm" variant="textStrong">
                <FileText />
                {g.openLogs}
              </Button>
            }
            description={g.diagnosticsDesc}
            id={settingElementId(SETTING_IDS.gateway.diagnostics)}
            title={g.diagnostics}
          />
        </div>
      )}

      {/* Preserve the full legacy page outside subpage navigation, without
          mounting registry editors in connection-only or recovery views. */}
      {embedded || standalone ? null : (
        <>
          <ConnectionsRegistrySection />
          {/* Per-connection driver for the transactional managed SSH update
              engine (#95942). Renders only when SSH sources are registered and
              the Electron main exposes connections.updateManaged. */}
          <ManagedUpdatesSection />
        </>
      )}
    </SettingsContent>
  )
}
