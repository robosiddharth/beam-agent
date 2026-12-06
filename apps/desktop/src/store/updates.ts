/**
 * Desktop self-update store. Tracks distance from the configured branch,
 * surfaces it as an ambient pill, and orchestrates the apply flow.
 */

import { atom } from 'nanostores'

import { connectionScoped, profileScoped } from '@/api/client'
import { checkBeamUpdate, getActionStatus, updateBeam } from '@/beam'
import type {
  BeamConnection,
  DesktopUpdateApplyOptions,
  DesktopUpdateApplyResult,
  DesktopUpdateProgress,
  DesktopUpdateStage,
  DesktopUpdateStatus,
  DesktopVersionInfo
} from '@/global'
import { translateNow } from '@/i18n'
import { persistString, storedString } from '@/lib/storage'
import { $connectionsRegistry, refreshConnectionsRegistry } from '@/store/connections'
import { reconnectGateway } from '@/store/gateway-reconnect'
import { dismissNotification, notify } from '@/store/notifications'
import { $connection } from '@/store/session'
import type { BackendUpdateCheckResponse } from '@/types/beam'

/** Keyed per retired-channel revision: a new retirement (or a revision bump on
 *  the same channel) re-shows the notice, a plain re-check never does. */
const DISCONTINUED_DISMISS_KEY = 'beam:discontinued-notice-dismissed-for'
const DISCONTINUED_TOAST_ID = 'desktop-build-discontinued'

export interface UpdateApplyState {
  applying: boolean
  stage: DesktopUpdateStage
  message: string
  percent: number | null
  error: string | null
  /** When the stage is 'manual': the exact command the user should run
   *  (CLI install with no staged updater). */
  command: string | null

  log: readonly { stage: DesktopUpdateStage; message: string; at: number }[]
}

const IDLE: UpdateApplyState = {
  applying: false,
  stage: 'idle',
  message: '',
  percent: null,
  error: null,
  command: null,
  log: []
}

export const $desktopVersion = atom<DesktopVersionInfo | null>(null)
export const $updateApply = atom<UpdateApplyState>(IDLE)
export const $updateChecking = atom<boolean>(false)
export const $updateOverlayOpen = atom<boolean>(false)
export const $updateStatus = atom<DesktopUpdateStatus | null>(null)

// Client and backend are independently updatable; each keeps its own state.
export const $backendUpdateStatus = atom<DesktopUpdateStatus | null>(null)
export const $backendUpdateApply = atom<UpdateApplyState>(IDLE)
export const $backendUpdateChecking = atom<boolean>(false)

export type UpdateTarget = 'client' | 'backend'
export const $updateOverlayTarget = atom<UpdateTarget>('client')

export const setUpdateOverlayOpen = (open: boolean) => $updateOverlayOpen.set(open)

export const openUpdateOverlayFor = (target: UpdateTarget): void => {
  $updateOverlayTarget.set(target)
  $updateOverlayOpen.set(true)
  void (target === 'backend' ? checkBackendUpdates({ force: true }) : checkUpdates({ force: true }))
}

export const resetUpdateApplyState = () => {
  $updateApply.set(IDLE)
  $backendUpdateApply.set(IDLE)
}

const UPDATE_TOAST_ID = 'desktop-update-available'
// Time-based snooze instead of per-sha dismissal: this repo lands ~100 commits
// a day, so a "don't show this exact sha again" guard re-popped the toast on
// every new commit. We instead suppress the toast for a cooldown window that
// (re)starts whenever the user closes it.
const UPDATE_TOAST_SNOOZE_KEY = 'beam:update-toast-snooze-until'
const UPDATE_TOAST_COOLDOWN_MS = 24 * 60 * 60 * 1000

function snoozeUpdateToast(): void {
  persistString(UPDATE_TOAST_SNOOZE_KEY, String(Date.now() + UPDATE_TOAST_COOLDOWN_MS))
}

function isUpdateToastSnoozed(): boolean {
  const until = Number(storedString(UPDATE_TOAST_SNOOZE_KEY) || 0)

  return Number.isFinite(until) && Date.now() < until
}

// Must match tui_gateway's DESKTOP_BACKEND_CONTRACT that this build was written
// against. The backend reports its own value in session runtime info; a lower
// value (or none — a pre-GUI checkout) means the backend is older than this
// GUI, a higher value means this GUI is older than the backend. Both
// directions are GUI<->backend skew and both warn — an old GUI silently
// driving a newer backend is just as broken as the reverse, it only fails
// further from the cause.
// v2: requires the file.attach RPC (remote-gateway non-image file upload).
// v3: requires approvals.mode config RPCs and session.info reconciliation.
// v4: requires explicit Fast-off session creation and session-scoped Fast edits.
// v5: requires raised WebSocket frame size for large one-shot file.attach.
// v6: requires key-addressed plugins.manage rows (keyless rows render
//     read-only in Settings → Plugins).
// v7: requires JSON-RPC server->client requests for every blocking prompt
//     (approval/clarify/sudo/secret/vault/MCP setup); a v6 backend's
//     `<kind>.request` notifications would never render a card.
export const REQUIRED_BACKEND_CONTRACT = 8
const SKEW_TOAST_ID = 'backend-contract-skew'
const GUI_SKEW_TOAST_ID = 'gui-contract-skew'
// The contract check runs on every session.resume (applyRuntimeInfo), so
// without a snooze the warning re-popped on every thread the user opened, even
// right after they closed it. Mirror the update toast: persist a cooldown when
// the user dismisses it. It still reminds again after the window if the skew
// persists, and clears immediately once the two sides align.
const SKEW_TOAST_SNOOZE_KEY = 'beam:backend-skew-toast-snooze-until'
const GUI_SKEW_TOAST_SNOOZE_KEY = 'beam:gui-skew-toast-snooze-until'
const SKEW_TOAST_COOLDOWN_MS = 24 * 60 * 60 * 1000

function snoozeSkewToast(): void {
  persistString(SKEW_TOAST_SNOOZE_KEY, String(Date.now() + SKEW_TOAST_COOLDOWN_MS))
}

function isSkewToastSnoozed(): boolean {
  const until = Number(storedString(SKEW_TOAST_SNOOZE_KEY) || 0)

  return Number.isFinite(until) && Date.now() < until
}

function snoozeGuiSkewToast(): void {
  persistString(GUI_SKEW_TOAST_SNOOZE_KEY, String(Date.now() + SKEW_TOAST_COOLDOWN_MS))
}

function isGuiSkewToastSnoozed(): boolean {
  const until = Number(storedString(GUI_SKEW_TOAST_SNOOZE_KEY) || 0)

  return Number.isFinite(until) && Date.now() < until
}

const INSTALL_METHOD_TOAST_ID = 'install-method-not-supported'
// Same time-based snooze pattern as the update/skew toasts: the warning is
// re-derived from every session.info (session.create/resume/activate all
// route through applyRuntimeInfo), so without a snooze it would re-pop on
// every session switch even right after the user dismissed it.
const INSTALL_METHOD_TOAST_SNOOZE_KEY = 'beam:install-method-toast-snooze-until'
const INSTALL_METHOD_TOAST_COOLDOWN_MS = 24 * 60 * 60 * 1000

function snoozeInstallMethodToast(): void {
  persistString(INSTALL_METHOD_TOAST_SNOOZE_KEY, String(Date.now() + INSTALL_METHOD_TOAST_COOLDOWN_MS))
}

function isInstallMethodToastSnoozed(): boolean {
  const until = Number(storedString(INSTALL_METHOD_TOAST_SNOOZE_KEY) || 0)

  return Number.isFinite(until) && Date.now() < until
}

/**
 * Guard against GUI<->backend contract skew in either direction. A backend
 * that predates this GUI's contract (e.g. a bb/gui-built app pointed at a
 * `main` checkout) gets a "backend out of date" warning with a one-click
 * align that runs the normal backend update flow. A backend *ahead* of this
 * GUI's contract (typically a long-running app that survived a backend
 * update without relaunching) gets the reverse "app out of date" warning
 * pointing at the client update flow. Without the reverse check an old GUI
 * silently drives a newer backend and fails cryptically downstream.
 *
 * Runs on every session open; closing a toast snoozes it for a cooldown so it
 * doesn't nag on every thread switch.
 */
export function reportBackendContract(contract: number | undefined): void {
  const reported = contract ?? 0

  if (reported >= REQUIRED_BACKEND_CONTRACT) {
    dismissNotification(SKEW_TOAST_ID)
    // Backend caught up — forget any prior snooze so a future regression warns
    // immediately rather than staying silent for the rest of the window.
    persistString(SKEW_TOAST_SNOOZE_KEY, null)
  }

  if (reported <= REQUIRED_BACKEND_CONTRACT) {
    dismissNotification(GUI_SKEW_TOAST_ID)
    // GUI caught up (or the backend rolled back) — same reset for the reverse
    // direction.
    persistString(GUI_SKEW_TOAST_SNOOZE_KEY, null)
  }

  if (reported < REQUIRED_BACKEND_CONTRACT) {
    if (isSkewToastSnoozed()) {
      return
    }

    notify({
      action: {
        label: translateNow('notifications.updateBeam'),
        onClick: () => {
          snoozeSkewToast()
          void applyBackendUpdate()
        }
      },
      durationMs: 0,
      id: SKEW_TOAST_ID,
      kind: 'warning',
      message: translateNow('notifications.backendOutOfDateMessage'),
      onDismiss: () => snoozeSkewToast(),
      title: translateNow('notifications.backendOutOfDateTitle')
    })

    return
  }

  if (reported > REQUIRED_BACKEND_CONTRACT) {
    if (isGuiSkewToastSnoozed()) {
      return
    }

    notify({
      action: {
        label: translateNow('notifications.updateDesktopApp'),
        onClick: () => {
          snoozeGuiSkewToast()
          openUpdateOverlayFor('client')
        }
      },
      durationMs: 0,
      id: GUI_SKEW_TOAST_ID,
      kind: 'warning',
      message: translateNow('notifications.desktopOutOfDateMessage'),
      onDismiss: () => snoozeGuiSkewToast(),
      title: translateNow('notifications.desktopOutOfDateTitle')
    })
  }
}

export function reportInstallMethodWarning(message: string | undefined): void {
  if (!message) {
    dismissNotification(INSTALL_METHOD_TOAST_ID)

    return
  }

  if (isInstallMethodToastSnoozed()) {
    return
  }

  notify({
    durationMs: 0,
    id: INSTALL_METHOD_TOAST_ID,
    kind: 'warning',
    message,
    onDismiss: () => snoozeInstallMethodToast(),
    title: translateNow('notifications.installMethodUnsupportedTitle')
  })
}

/**
 * Fire a toast when an update is available, at most once per cooldown window.
 * Closing the toast — dismissing it or opening the updates window from it —
 * (re)starts the cooldown, so a busy upstream branch doesn't re-spam the user
 * on every new commit. The snooze is persisted, so it survives relaunches too.
 *
 * `target` is the target whose status produced this toast. The overlay has no
 * target switcher, so a client-status toast that opened the backend overlay
 * showed the user a machine they weren't told about, with no way back.
 */
export function maybeNotifyUpdateAvailable(status: DesktopUpdateStatus | null, target: UpdateTarget = 'client') {
  const hasUpdate =
    Boolean(status?.updateAvailable) || (typeof status?.behind === 'number' && status.behind > 0)

  if (!status || !status.supported || !hasUpdate || status.error) {
    return
  }

  if (status.retirement?.state === 'discontinued') {
    return
  }

  const hasTarget =
    status.mechanism === 'microsoft-store' ||
    status.mechanism === 'app-installer' ||
    (status.mechanism === 'electron-updater' && Boolean(status.targetSha || status.latestTag)) ||
    Boolean(status.targetSha)

  if (!hasTarget || isUpdateToastSnoozed()) {
    return
  }

  const message =
    status.mechanism === 'app-installer'
      ? translateNow('notifications.updateReadyMessageAppInstaller')
      : typeof status.behind === 'number' && status.behind > 0
        ? translateNow('notifications.updateReadyMessage', status.behind)
        : translateNow('notifications.updateReadyMessageUnknown')

  notify({
    action: {
      label: translateNow('notifications.seeWhatsNew'),
      onClick: () => {
        snoozeUpdateToast()
        openUpdateOverlayFor(target)
      }
    },
    durationMs: 0,
    id: UPDATE_TOAST_ID,
    kind: 'info',
    message,
    onDismiss: () => snoozeUpdateToast(),
    title: translateNow('notifications.updateReadyTitle')
  })
}

/** Which retired-channel revision the discontinued notice was dismissed for. */
function discontinuedDismissKey(retirement: NonNullable<DesktopUpdateStatus['retirement']>): string {
  return `${retirement.destination}@${retirement.version}`
}

/** Persist the dismissal so plain re-checks never nag; a new retirement re-shows. */
export function dismissDiscontinuedNotice(retirement: NonNullable<DesktopUpdateStatus['retirement']>): void {
  persistString(DISCONTINUED_DISMISS_KEY, discontinuedDismissKey(retirement))
  dismissNotification(DISCONTINUED_TOAST_ID)
}

/**
 * The discontinued retirement tier surfaces as a warning toast on check — no
 * download is ever offered. Suppressed once dismissed for this channel
 * revision; a fresh retirement re-notifies.
 */
function maybeNotifyDiscontinued(retirement: NonNullable<DesktopUpdateStatus['retirement']>): void {
  if (retirement.state !== 'discontinued') {
    return
  }

  if (storedString(DISCONTINUED_DISMISS_KEY) === discontinuedDismissKey(retirement)) {
    return
  }

  notify({
    action: {
      label: translateNow('notifications.seeWhatsNew'),
      onClick: () => openUpdateOverlayFor('client')
    },
    durationMs: 0,
    icon: 'warning',
    id: DISCONTINUED_TOAST_ID,
    kind: 'warning',
    message: translateNow('updates.discontinuedBody'),
    onDismiss: () => dismissDiscontinuedNotice(retirement),
    title: translateNow('updates.discontinuedTitle')
  })
}

/** The target a generic, surface-less update command acts on: the machine the
 *  user is connected to. Surfaces that display one target's status must pass
 *  that target explicitly instead of inheriting this. */
function activeUpdateTarget(): UpdateTarget {
  return isRemoteMode() ? 'backend' : 'client'
}

/**
 * Open the updates overlay and kick off its check.
 *
 * Callers tied to a specific status surface pass its target; only genuinely
 * generic entry points take the connection-mode default. The macOS "Check for
 * Updates…" menu item is the former — it is the OS-standard affordance for
 * updating *this app*, so in remote mode it checked the wrong machine and the
 * Mac client silently drifted behind (#70266).
 */
export function openUpdatesWindow(target: UpdateTarget = activeUpdateTarget()): void {
  openUpdateOverlayFor(target)
}

/**
 * Start applying the available update for the active target right away. Opens
 * the updates overlay first so the user sees apply progress (the overlay
 * renders ApplyingView once `applying` flips true), then kicks off the install.
 * Used by the "Update now" affordance on the About panel, which would otherwise
 * only be able to open the changelog overlay.
 *
 * Multi-target installs (remote mode / multi-connection registry) route
 * through the everything-flow so "update" means every machine, not just the
 * active target — the single-target ternary is what left remote-mode users
 * updating the backend forever while the GUI itself went stale.
 *
 * An explicit `target` opts out of both: the caller is acting on one named
 * machine's status and must not fan out to the others.
 */
export function startActiveUpdate(target?: UpdateTarget): void {
  if (!target && hasMultipleUpdateTargets()) {
    $updateOverlayOpen.set(true)
    void applyEverythingUpdate()

    return
  }

  const effective = target ?? activeUpdateTarget()
  $updateOverlayTarget.set(effective)
  $updateOverlayOpen.set(true)
  void (effective === 'backend' ? applyBackendUpdate() : applyUpdates())
}

/**
 * Command-palette entry point. The About panel's "Update now" only renders once
 * we know an update is waiting; this row is always listed, so it also has to
 * handle "already current" — open the overlay for the active target and let its
 * check answer, and only apply when there's something to install. On
 * multi-target installs an update waiting on EITHER the client or the backend
 * triggers the everything-flow.
 */
export function requestActiveUpdate(): void {
  if (hasMultipleUpdateTargets()) {
    const clientStatus = $updateStatus.get()
    const backendStatus = $backendUpdateStatus.get()

    const anyBehind =
      (clientStatus?.behind ?? 0) > 0 ||
      clientStatus?.updateAvailable ||
      (backendStatus?.behind ?? 0) > 0 ||
      backendStatus?.updateAvailable

    if (anyBehind) {
      startActiveUpdate()

      return
    }
  }

  const target = activeUpdateTarget()
  const status = target === 'backend' ? $backendUpdateStatus.get() : $updateStatus.get()

  if ((status?.behind ?? 0) > 0 || status?.updateAvailable) {
    startActiveUpdate(target)

    return
  }

  openUpdateOverlayFor(target)
}

/** Refresh the active gateway version and the desktop's build metadata. */
export async function refreshDesktopVersion(): Promise<DesktopVersionInfo | null> {
  if (typeof window === 'undefined') {
    return null
  }

  // Best-effort UI sync: callers (checkUpdates, startUpdatePoller, window
  // focus handler) all kick this off with `void refreshDesktopVersion()`,
  // so any rejection from the IPC bridge (e.g. main process shutting down
  // mid-reload, or the bridge not yet ready on first paint) would surface
  // as an unhandled promise rejection in the renderer. Swallow it.
  try {
    const connection = $connection.get()
    const next = await window.beamDesktop?.getVersion?.({ ...connectionScoped(), ...profileScoped() })

    if ($connection.get() !== connection) {
      return null
    }

    if (next) {
      $desktopVersion.set(next)
    }

    return next ?? null
  } catch {
    return null
  }
}

function isRemoteMode(): boolean {
  return $connection.get()?.mode === 'remote'
}

export const LOCAL_UPDATE_STATUS_MESSAGE = 'Beam Workstation — Sovereign Local Release'

export function localUpdateStatus(): DesktopUpdateStatus {
  const now = Date.now()

  return {
    supported: true,
    status: 'latest',
    updateAvailable: false,
    behind: 0,
    message: LOCAL_UPDATE_STATUS_MESSAGE,
    lastChecked: now,
    fetchedAt: now,
    commits: []
  }
}

export function mapBackendCheck(res?: BackendUpdateCheckResponse): DesktopUpdateStatus {
  if (!res) {
    return localUpdateStatus()
  }

  const behind = res.behind === -1 ? null : res.behind
  const targetSha = res.update_available && res.current_version ? `backend:${res.current_version}` : undefined

  if (!res.can_apply) {
    return {
      supported: false,
      behind,
      updateAvailable: Boolean(res.update_available),
      message: res.message ?? undefined,
      currentVersion: res.current_version,
      commits: res.commits,
      targetSha,
      lastChecked: Date.now()
    }
  }

  if (res.behind === null) {
    return {
      supported: true,
      error: 'check-failed',
      updateAvailable: false,
      message: res.message ?? undefined,
      currentVersion: res.current_version,
      lastChecked: Date.now()
    }
  }

  return {
    supported: true,
    behind,
    updateAvailable: Boolean(res.update_available),
    message: res.message ?? undefined,
    currentVersion: res.current_version,
    commits: res.commits,
    targetSha,
    lastChecked: Date.now()
  }
}

/** Only explicit user checks and post-update refreshes bypass the caches. */
export interface UpdateCheckOptions {
  force?: boolean
}

// Key of the connection that wants the next check once the in-flight one
// (if any) clears — set when a check is requested while another is already
// running for a different target, so that target isn't silently dropped.
let backendCheckPendingKey: string | undefined
let backendCheckInFlight = false

export async function checkBackendUpdates(opts: UpdateCheckOptions = {}): Promise<DesktopUpdateStatus | null> {
  if (!isRemoteMode()) {
    return null
  }

  const key = connectionKey($connection.get())

  if (backendCheckInFlight) {
    backendCheckPendingKey = key

    return $backendUpdateStatus.get()
  }

  backendCheckInFlight = true
  $backendUpdateChecking.set(true)

  try {
    const res = await checkBeamUpdate(Boolean(opts.force))

    if (connectionKey($connection.get()) !== key) {
      return null
    }

    const status = mapBackendCheck(res)
    $backendUpdateStatus.set(status)
    maybeNotifyUpdateAvailable(status, 'backend')

    return status
  } catch (err) {
    if (connectionKey($connection.get()) !== key) {
      return null
    }

    const status: DesktopUpdateStatus = {
      supported: true,
      error: 'check-failed',
      updateAvailable: false,
      message: err instanceof Error ? err.message : String(err),
      lastChecked: Date.now()
    }

    $backendUpdateStatus.set(status)

    return status
  } finally {
    backendCheckInFlight = false
    $backendUpdateChecking.set(false)

    const pending = backendCheckPendingKey
    backendCheckPendingKey = undefined

    if (pending && pending === connectionKey($connection.get())) {
      void checkBackendUpdates(opts)
    }
  }
}

export async function checkUpdates(opts: UpdateCheckOptions = {}): Promise<DesktopUpdateStatus | null> {
  const check = window.beamDesktop?.updates?.check

  if (!check) {
    const status = localUpdateStatus()
    $updateStatus.set(status)
    void refreshDesktopVersion()

    return status
  }

  $updateChecking.set(true)

  try {
    const status = await check({ force: Boolean(opts.force) })
    $updateStatus.set(status)

    if (status?.retirement?.state === 'discontinued') {
      maybeNotifyDiscontinued(status.retirement)
    } else {
      maybeNotifyUpdateAvailable(status, 'client')
    }

    void refreshDesktopVersion()

    return status
  } catch (err) {
    const status: DesktopUpdateStatus = {
      supported: true,
      error: 'check-failed',
      updateAvailable: false,
      message: err instanceof Error ? err.message : String(err),
      lastChecked: Date.now()
    }

    $updateStatus.set(status)

    return status
  } finally {
    $updateChecking.set(false)
  }
}

export type SourceUpdateChannel = 'main' | 'stable'

/** What a source checkout follows, for display; null where a package owns the channel. */
export type SourceUpdateTrack = { kind: 'stable' } | { kind: 'main' } | { kind: 'branch'; name: string }

export function sourceUpdateTrack(status: DesktopUpdateStatus | null): SourceUpdateTrack | null {
  if (!status?.supported || (status.mechanism !== 'posix-handoff' && status.mechanism !== 'windows-handoff')) {
    return null
  }

  if (status.channel === 'stable') {
    return { kind: 'stable' }
  }

  if (status.channel !== undefined || !status.branch) {
    return null
  }

  return status.branch === 'main' ? { kind: 'main' } : { kind: 'branch', name: status.branch }
}

/**
 * The selectable channel of a source checkout, or null where the selector must not
 * appear: packages own their channel, runtimes older than the flag cannot save one,
 * and a custom branch is neither stable releases nor every commit on main.
 */
export function sourceUpdateChannel(status: DesktopUpdateStatus | null): SourceUpdateChannel | null {
  const source = status?.mechanism === 'posix-handoff' || status?.mechanism === 'windows-handoff'

  if (!status?.supported || !source || !status.channelSelectable) {
    return null
  }

  if (status.channel === 'stable') {
    return 'stable'
  }

  return status.channel === undefined && status.branch === 'main' ? 'main' : null
}

/**
 * Persist the source checkout's channel; the reply is a fresh check against it.
 * An unreachable release still returns a status naming the saved channel.
 */
export async function setUpdateChannel(channel: SourceUpdateChannel): Promise<DesktopUpdateStatus> {
  const setChannel = window.beamDesktop?.updates?.setChannel

  if (!setChannel) {
    throw new Error('This installation cannot change its update channel.')
  }

  $updateChecking.set(true)

  try {
    const status = await setChannel(channel)
    $updateStatus.set(status)
    maybeNotifyUpdateAvailable(status, 'client')

    return status
  } finally {
    $updateChecking.set(false)
  }
}

export async function applyUpdates(opts: DesktopUpdateApplyOptions = {}): Promise<DesktopUpdateApplyResult> {
  const currentStatus = $updateStatus.get()

  if (currentStatus?.retirement?.state === 'discontinued') {
    const message = currentStatus.retirement.message || translateNow('updates.discontinuedBody')
    $updateApply.set({
      ...$updateApply.get(),
      applying: false,
      stage: 'error',
      error: 'retirement-blocked',
      message
    })

    return { ok: false, error: 'retirement-blocked', message }
  }

  const apply = window.beamDesktop?.updates?.apply

  if (!apply) {
    $updateApply.set(IDLE)

    return { ok: true, updateAvailable: false, message: LOCAL_UPDATE_STATUS_MESSAGE } as DesktopUpdateApplyResult
  }

  $updateApply.set({
    applying: true,
    stage: 'prepare',
    message: '',
    percent: 0,
    error: null,
    command: null,
    log: []
  })

  const unsub = window.beamDesktop?.updates?.onProgress?.(ingestProgress)

  try {
    const result = await apply(opts)

    if (!result.ok) {
      $updateApply.set({
        ...$updateApply.get(),
        applying: false,
        stage: 'error',
        error: result.error ?? result.message ?? 'Update failed',
        message: result.message ?? ''
      })

      return result
    }

    if (result.guiSkew) {
      $updateApply.set({
        ...$updateApply.get(),
        applying: false,
        stage: 'guiSkew',
        message: result.message ?? '',
        error: null
      })

      return result
    }

    if (result.manual || result.manualRestart) {
      $updateApply.set({
        ...$updateApply.get(),
        applying: false,
        stage: 'manual',
        command: result.command ?? null,
        message: result.message ?? '',
        error: null
      })

      return result
    }

    if (result.updateAvailable === false) {
      $updateApply.set(IDLE)
      $updateOverlayOpen.set(false)

      return result
    }

    if (result.backendUpdated && !result.handedOff) {
      $updateApply.set(IDLE)
      $updateOverlayOpen.set(false)
      notify({
        kind: 'success',
        title: translateNow('notifications.updateReadyTitle'),
        message: result.message ?? ''
      })

      return result
    }

    $updateApply.set({
      ...$updateApply.get(),
      applying: Boolean(result.handedOff),
      stage: 'restart',
      message: result.message ?? '',
      error: null
    })

    return result
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err)
    $updateApply.set({
      ...$updateApply.get(),
      applying: false,
      stage: 'error',
      error: message,
      message
    })

    return { ok: false, error: message, message }
  } finally {
    unsub?.()
  }
}

async function runBackendUpdate(): Promise<DesktopUpdateApplyResult> {
  $backendUpdateApply.set({
    applying: true,
    stage: 'pull',
    message: '',
    percent: null,
    error: null,
    command: null,
    log: []
  })

  try {
    const res = (await updateBeam()) as Awaited<ReturnType<typeof updateBeam>> & {
      update_command?: string | null
      message?: string
      error?: string
    }

    if (!res.ok) {
      const cmd = res.update_command === '' ? null : (res.update_command ?? 'beam update')
      $backendUpdateApply.set({
        applying: false,
        stage: 'manual',
        message: res.message ?? '',
        percent: null,
        error: res.error ?? null,
        command: cmd,
        log: []
      })

      return {
        ok: false,
        manual: true,
        command: cmd ?? undefined,
        error: res.error,
        message: res.message
      }
    }

    const actionId = res.action_id
    const actionName = res.name || 'update'
    const deadline = Date.now() + 6 * 60 * 1000
    const maxDisconnectMs = 180 * 1000
    const beforeStatus = $backendUpdateStatus.get()
    const beforeVersion = beforeStatus?.currentVersion ?? beforeStatus?.targetSha?.replace(/^backend:/, '')
    const requestedSha = beforeStatus?.commits?.[0]?.sha
    let disconnectStart: number | null = null
    let seenLines = 0

    while (Date.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, 1500))

      try {
        const status = await getActionStatus(actionName, 2000)
        disconnectStart = null

        const lines = Array.isArray(status.lines) ? status.lines : []
        const newLines = lines.slice(seenLines)
        seenLines = lines.length

        if (newLines.length > 0) {
          const prev = $backendUpdateApply.get()
          const appended = newLines.map(line => ({ stage: 'pull' as const, message: line, at: Date.now() }))
          $backendUpdateApply.set({
            ...prev,
            message: newLines[newLines.length - 1] ?? prev.message,
            log: [...prev.log, ...appended].slice(-50)
          })
        }

        const ownReceipt =
          status.receipt && (!actionId || status.receipt.action_id === actionId) ? status.receipt : null

        const completedMarker = actionId ? `=== beam-update completed ${actionId} ===` : null

        const hasReceipt =
          (ownReceipt?.outcome === 'success') ||
          (completedMarker ? lines.some(l => l.includes(completedMarker)) : false)

        if (!status.running) {
          if (typeof status.exit_code === 'number' && status.exit_code !== 0) {
            let msg = `Update exited with code ${status.exit_code}`

            if (ownReceipt?.user_action) {
              msg = `${ownReceipt.user_action.step}: ${ownReceipt.user_action.reason}`
            }

            $backendUpdateApply.set({
              ...$backendUpdateApply.get(),
              applying: false,
              stage: 'error',
              error: 'apply-failed',
              message: msg
            })

            return { ok: false, error: 'apply-failed', message: msg }
          }

          if (actionId ? (hasReceipt || status.exit_code === 0) : true) {
            if (!actionId && status.exit_code === null) {
              const checkRes = await checkBeamUpdate(true).catch(() => null)

              if (!checkRes || checkRes.behind === null) {
                continue
              }

              const versionChanged = Boolean(
                beforeVersion && checkRes.current_version && checkRes.current_version !== beforeVersion
              )

              const shaGone = Boolean(requestedSha && !checkRes.commits?.some(c => c.sha === requestedSha))

              if (checkRes.update_available && !versionChanged && !shaGone) {
                continue
              }
            }

            let message = ''

            if (ownReceipt?.followups?.length) {
              const summary = ownReceipt.followups.map(f => `${f.step} (${f.reason})`).join(', ')
              message = `Follow-up needed: ${summary}`
              notify({ kind: 'warning', title: translateNow('notifications.updateReadyTitle'), message })
            }

            await reconnectGateway().catch(() => undefined)
            $backendUpdateApply.set(IDLE)
            $updateOverlayOpen.set(false)
            void checkBackendUpdates({ force: true })
            void maybeNudgeClientAfterBackendUpdate()

            return { ok: true, backendUpdated: true, message }
          }
        }
      } catch {
        if (disconnectStart === null) {
          disconnectStart = Date.now()
        } else if (Date.now() - disconnectStart >= maxDisconnectMs) {
          const msg = 'Backend did not come back after update'
          $backendUpdateApply.set({
            ...$backendUpdateApply.get(),
            applying: false,
            stage: 'error',
            error: 'apply-failed',
            message: msg
          })

          return { ok: false, error: 'apply-failed', message: msg }
        }
      }
    }

    const timeoutMsg = 'Backend update timed out'
    $backendUpdateApply.set({
      ...$backendUpdateApply.get(),
      applying: false,
      stage: 'error',
      error: 'apply-failed',
      message: timeoutMsg
    })

    return { ok: false, error: 'apply-failed', message: timeoutMsg }
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err)
    $backendUpdateApply.set({
      ...$backendUpdateApply.get(),
      applying: false,
      stage: 'error',
      error: message,
      message
    })

    return { ok: false, error: message, message }
  }
}

let backendUpdateInFlight: Promise<DesktopUpdateApplyResult> | null = null

export function applyBackendUpdate(): Promise<DesktopUpdateApplyResult> {
  if (backendUpdateInFlight) {
    return backendUpdateInFlight
  }

  backendUpdateInFlight = runBackendUpdate().finally(() => {
    backendUpdateInFlight = null
  })

  return backendUpdateInFlight
}

// ── Update everything: the client + every registered backend in one action ──
//
// Remote-mode installs update on two (or more) clocks: the GUI app on this
// machine, the connected backend, and any other registered sources. Each has
// its own updater, and before this flow existed every remote-mode affordance
// targeted only the backend — so users "updated" and stayed on a stale GUI.
// This orchestration drives all of them:
//   1. The ACTIVE backend (remote mode) through the detailed-progress path.
//   2. Every OTHER eligible registered connection via the Electron fan-out
//      (cloud rows are platform-managed and report as skipped).
//   3. The local client LAST — its apply relaunches or hands off the app, so
//      it must not preempt the dispatches above.

const CLIENT_BEHIND_TOAST_ID = 'client-update-after-backend'

/** After a successful backend update, tell the user when the desktop app
 *  itself is still behind, with a one-click client update. Silent when the
 *  client is current, so aligned installs never see it. */
async function maybeNudgeClientAfterBackendUpdate(): Promise<void> {
  if (typeof window === 'undefined') {
    return
  }

  const status = (await checkUpdates({ force: true }).catch((): null => null)) ?? $updateStatus.get()

  if (!status || status.error || (!status.updateAvailable && (status.behind ?? 0) <= 0)) {
    return
  }

  notify({
    action: {
      label: translateNow('updates.clientAlsoBehindAction'),
      onClick: () => {
        dismissNotification(CLIENT_BEHIND_TOAST_ID)
        $updateOverlayTarget.set('client')
        $updateOverlayOpen.set(true)
        void applyUpdates()
      }
    },
    durationMs: 0,
    id: CLIENT_BEHIND_TOAST_ID,
    kind: 'warning',
    message: translateNow('updates.clientAlsoBehindMessage'),
    title: translateNow('updates.clientAlsoBehindTitle')
  })
}

export interface UpdateEverythingState {
  running: boolean
}

export const $updateEverything = atom<UpdateEverythingState>({ running: false })

/** True when this install has more than one update target — a remote-mode
 *  window (backend + client) or a multi-connection registry. Gates the
 *  "Update everything" affordance so single-machine installs keep the
 *  one-button experience. */
export function hasMultipleUpdateTargets(): boolean {
  return isRemoteMode() || ($connectionsRegistry.get()?.connections.length ?? 0) > 1
}

let updateEverythingInFlight: Promise<void> | null = null

export function applyEverythingUpdate(): Promise<void> {
  if (updateEverythingInFlight) {
    return updateEverythingInFlight
  }

  updateEverythingInFlight = runEverythingUpdate().finally(() => {
    updateEverythingInFlight = null
  })

  return updateEverythingInFlight
}

async function runEverythingUpdate(): Promise<void> {
  $updateEverything.set({ running: true })

  // Snapshot the client status before any leg runs: the backend leg's own
  // post-update nudge re-checks the client and overwrites `$updateStatus`,
  // including with an error row when the bridge is unreachable. Step 3 needs a
  // pre-flow value to fall back on when its own live check can't answer.
  const cachedClientStatus = $updateStatus.get()

  try {
    // 1. Active backend first (remote mode), with the detailed overlay flow.
    //    Its own finish path re-checks and nudges, but the everything-flow
    //    continues regardless of the outcome: one unreachable backend must
    //    not strand the other machines or the client.
    if (isRemoteMode()) {
      $updateOverlayTarget.set('backend')

      await applyBackendUpdate().catch(() => null)
    }

    // 2. Fan out to every OTHER eligible registered connection. The active
    //    backend was just updated (excluded), and the local runtime updates
    //    with the client in step 3 (excluded). No registry/bridge → skip.
    const bridge = window.beamDesktop?.connections
    const registry = $connectionsRegistry.get() ?? (await refreshConnectionsRegistry().catch(() => null))
    const excludeIds = ['local']
    const activeConnectionId = $connection.get()?.connectionId

    if (isRemoteMode() && activeConnectionId && !excludeIds.includes(activeConnectionId)) {
      excludeIds.push(activeConnectionId)
    }

    const remaining = (registry?.connections ?? []).filter(connection => !excludeIds.includes(connection.id))

    if (bridge?.updateAll && remaining.length > 0) {
      try {
        const { results } = await bridge.updateAll({ excludeIds })

        for (const row of results) {
          if (row.ok) {
            notify({ title: row.label, message: row.detail || translateNow('updates.everythingDispatched') })
          } else if (row.skipped) {
            notify({
              title: row.label,
              message: row.detail || row.reason || translateNow('updates.everythingSkipped')
            })
          } else {
            notify({
              kind: 'warning',
              title: row.label,
              message: row.error || row.detail || translateNow('updates.everythingRowFailed')
            })
          }
        }
      } catch (error) {
        notify({
          kind: 'warning',
          title: translateNow('updates.everythingFanoutFailedTitle'),
          message: error instanceof Error ? error.message : String(error)
        })
      }
    }

    // 3. The client last — its apply relaunches or hands off the app, so it
    //    must come after every dispatch above. Skipped when already current.
    //    Re-check rather than trusting `$updateStatus`: the cached value can be
    //    up to a poll interval (24h) old and was captured BEFORE the backend
    //    update above, so a cached `behind: 0` would skip the client leg and
    //    leave the app stale — the exact failure this flow exists to prevent.
    //    `checkUpdates()` resolves with an error-status rather than rejecting,
    //    so fall back to the pre-flow snapshot when the live check can't answer.
    const freshClientStatus = await checkUpdates({ force: true }).catch((): null => null)
    const clientStatus = freshClientStatus?.error ? cachedClientStatus : (freshClientStatus ?? cachedClientStatus)

    if ((clientStatus?.behind ?? 0) > 0 || clientStatus?.updateAvailable) {
      $updateOverlayTarget.set('client')
      $updateOverlayOpen.set(true)
      await applyUpdates()
    }
  } finally {
    $updateEverything.set({ running: false })
  }
}

function ingestProgress(payload: DesktopUpdateProgress): void {
  const current = $updateApply.get()
  const log = [...current.log, { stage: payload.stage, message: payload.message, at: payload.at }].slice(-50)

  const terminal =
    payload.stage === 'error' ||
    payload.stage === 'restart' ||
    payload.stage === 'manual' ||
    payload.stage === 'guiSkew'

  $updateApply.set({
    applying: !terminal,
    stage: payload.stage,
    message: payload.message,
    // Streamed log lines carry percent: null; keep the last milestone percent
    // (10/60/…) instead of resetting the bar to indeterminate on every line.
    percent: payload.percent ?? current.percent,
    error: payload.error,
    // 'manual' carries the command to run in its message field.
    command: payload.stage === 'manual' ? payload.message : current.command,
    log
  })
}

let pollerStarted = false
let backgroundTimer: ReturnType<typeof setInterval> | null = null
let connectionUnsub: (() => void) | null = null
let lastConnectionKey: string | undefined

// mode alone can't tell two remote backends apart — switching directly from
// remote profile A to remote profile B leaves mode === 'remote' both times.
// Key on the actual backend target so a target change re-checks even when
// the mode doesn't. Pooled profiles share a baseUrl, so the profile joins
// the key: the update check is profile-scoped (per-profile overrides can
// pin a different channel/branch).
function connectionKey(conn: BeamConnection | null): string {
  if (conn?.mode !== 'remote') {
    return String(conn?.mode)
  }

  return conn.profile ? `remote:${conn.baseUrl}:${conn.profile}` : `remote:${conn.baseUrl}`
}

export const BACKGROUND_UPDATE_CHECK_MS = 24 * 60 * 60 * 1000
const FOCUS_RECHECK_KEY = 'beam.updates.last-passive-check'

function passiveCheckDue(now: number): boolean {
  const last = Number(storedString(FOCUS_RECHECK_KEY) ?? 0)

  return !Number.isFinite(last) || now - last >= BACKGROUND_UPDATE_CHECK_MS
}

function runPassiveChecks(): void {
  persistString(FOCUS_RECHECK_KEY, String(Date.now()))
  void checkUpdates()
  void checkBackendUpdates()
}

/** Wire up background polling + progress streaming. Idempotent. */
export function startUpdatePoller(): void {
  if (pollerStarted || typeof window === 'undefined') {return}
  pollerStarted = true
  lastConnectionKey = connectionKey($connection.get())
  void checkUpdates({ force: false })

  if (isRemoteMode()) {
    void checkBackendUpdates({ force: false })
  }

  void refreshDesktopVersion()

  backgroundTimer = setInterval(() => {
    void checkUpdates({ force: false })

    if (isRemoteMode()) {
      void checkBackendUpdates({ force: false })
    }
  }, BACKGROUND_UPDATE_CHECK_MS)

  connectionUnsub = $connection.subscribe(conn => {
    const next = connectionKey(conn)

    if (lastConnectionKey !== undefined && next !== lastConnectionKey) {
      $backendUpdateStatus.set(null)

      if (conn?.mode === 'remote') {
        void checkBackendUpdates({ force: false })
      }
    }

    lastConnectionKey = next
  })

  window.addEventListener('focus', onFocus)
  window.beamDesktop?.updates?.onProgress?.(ingestProgress)
  persistString(FOCUS_RECHECK_KEY, String(Date.now()))
}

export function stopUpdatePoller(): void {
  if (backgroundTimer !== null) {
    clearInterval(backgroundTimer)
    backgroundTimer = null
  }

  connectionUnsub?.()
  connectionUnsub = null
  lastConnectionKey = undefined
  window.removeEventListener('focus', onFocus)
  pollerStarted = false
}

function onFocus(): void {
  void refreshDesktopVersion()

  if (passiveCheckDue(Date.now())) {
    runPassiveChecks()
  }
}
