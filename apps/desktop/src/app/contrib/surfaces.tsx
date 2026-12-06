/**
 * Wiring surfaces — each pane is its own memoized component. Every surface
 * reads the reactive state it renders from at the leaf (its own atom
 * subscriptions) and reaches the controller's callbacks through the stable
 * `actions` bag, so a state change scoped to one surface (or a bare
 * wiring-controller tick) never re-renders another. This is what keeps the
 * layout tree's zones independently rendered — the whole point of the shell.
 */

import { useStore } from '@nanostores/react'
import { type ComponentProps, lazy, memo, type ReactNode, Suspense, useEffect, useMemo } from 'react'
import { Navigate, Route, Routes, useNavigate, useParams } from 'react-router'

import { ErrorBoundary } from '@/components/error-boundary'
import { revealTreePane } from '@/components/pane-shell/tree/store'
import { Codicon } from '@/components/ui/codicon'
import { ContribBoundary, ContribRender } from '@/contrib/react/boundary'
import { useContributions } from '@/contrib/react/use-contributions'
import { $activeConnectionId } from '@/store/connections'
import { $gateway } from '@/store/gateway'
import { $guideOpening } from '@/store/onboarding-gate'
import { $chatOnboardingSolo } from '@/store/onboarding-intro'
import { $activeGatewayProfile } from '@/store/profile'
import { $freshDraftReady, $gatewayState } from '@/store/session'

import { ChatView } from '../chat'
import { ChatSidebar } from '../chat/sidebar'
import { TerminalPaneChrome } from '../right-sidebar/terminal/chrome'
import { contributedRoutes, NEW_CHAT_ROUTE, ROUTES_AREA, sessionRoute } from '../routes'
import { useStatusSnapshot } from '../shell/hooks/use-status-snapshot'
import { useStatusbarItems } from '../shell/hooks/use-statusbar-items'
import { ModelMenuPanel } from '../shell/model-menu-panel'
import { ReasoningMenuPanel } from '../shell/reasoning-menu-panel'
import { StatusbarControls } from '../shell/statusbar-controls'

import { latestChatActions, latestSidebarActions } from './latest-actions'
import { setStatusbarItemGroup, useStatusbarContributions } from './panes'
import type { SidebarActions, WiringActions } from './types'

// Same lazy-view split as DesktopController — pages load on demand. The
// full-page views the workspace route table mounts live here; overlay views
// (agents/settings/…) are the controller's and stay in wiring.tsx.
const ArtifactsView = lazy(async () => ({ default: (await import('../artifacts')).ArtifactsView }))
const BeamStoreRoomPane = lazy(async () => ({
  default: (await import('../files/beam-storeroom-pane')).BeamStoreRoomPane
}))
const BeamWorkPane = lazy(async () => ({ default: (await import('../workspace/beam-work-pane')).BeamWorkPane }))
const BeamCalendarPane = lazy(async () => ({
  default: (await import('../workspace/beam-calendar-pane')).BeamCalendarPane
}))
const OfficePackPane = lazy(async () => ({ default: (await import('../office/office-pack-pane')).OfficePackPane }))
const WorkspaceHubPane = lazy(async () => ({
  default: (await import('../workspace/workspace-hub-pane')).WorkspaceHubPane
}))
const MessagingView = lazy(async () => ({ default: (await import('../messaging')).MessagingView }))
const CapabilitiesView = lazy(async () => ({ default: (await import('../capabilities')).CapabilitiesView }))

export function LegacySessionRedirect() {
  const { sessionId } = useParams()

  return <Navigate replace to={sessionId ? sessionRoute(sessionId) : NEW_CHAT_ROUTE} />
}

/** /office/:appId — the Office Pack launcher or, with an id, that editor. */
function OfficePackPaneRoute() {
  const { appId } = useParams()

  return <OfficePackPane focusApp={appId} />
}

export const SidebarSurface = memo(function SidebarSurface({
  actions,
  currentView
}: {
  actions: SidebarActions
  currentView: ComponentProps<typeof ChatSidebar>['currentView']
}) {
  const latestActions = useMemo(() => latestSidebarActions(actions), [actions])

  return <ChatSidebar currentView={currentView} {...latestActions} />
})

export const TerminalSurface = memo(function TerminalSurface() {
  return (
    <div className="relative flex h-full min-h-0 flex-col overflow-hidden bg-(--ui-terminal-surface-background)">
      <TerminalPaneChrome />
    </div>
  )
})

/** Owns the statusbar's own data hooks (status snapshot poll, contributed
 *  items) so its 15s refresh — and any statusbar-only churn — re-renders the
 *  bar alone, never the chat/sidebar/terminal. */
export const StatusbarSurface = memo(function StatusbarSurface({
  actions,
  agentsOpen,
  chatOpen,
  commandCenterOpen
}: {
  actions: WiringActions
  agentsOpen: boolean
  chatOpen: boolean
  commandCenterOpen: boolean
}) {
  const activeConnectionId = useStore($activeConnectionId)
  const activeGatewayProfile = useStore($activeGatewayProfile)
  const gatewayState = useStore($gatewayState)
  const guideOpening = useStore($guideOpening)
  const demoLayout = useStore($chatOnboardingSolo)
  const freshDraftReady = useStore($freshDraftReady)
  const gatewayScope = `${activeConnectionId ?? ''}\0${activeGatewayProfile}`
  const { inferenceStatus, statusSnapshot } = useStatusSnapshot(gatewayState, actions.requestGateway, gatewayScope)
  const extraLeftItems = useStatusbarContributions('left')
  const extraRightItems = useStatusbarContributions('right')

  const { leftStatusbarItems, statusbarItems } = useStatusbarItems({
    agentsOpen,
    changeSessionCwd: actions.changeSessionCwd,
    chatOpen,
    commandCenterOpen,
    extraLeftItems,
    extraRightItems,
    freshDraftReady,
    gatewayState,
    inferenceStatus,
    openAgents: actions.openAgents,
    openCommandCenterSection: actions.openCommandCenterSection,
    requestGateway: actions.requestGateway,
    statusSnapshot,
    toggleCommandCenter: actions.toggleCommandCenter
  })

  // The demo layout (first-run intro) has no status bar.
  return guideOpening || demoLayout ? null : <StatusbarControls items={statusbarItems} leftItems={leftStatusbarItems} />
})

function BotsRedirect() {
  useEffect(() => {
    revealTreePane('beam-bots:pane')
  }, [])

  return null
}

/** The workspace pane: the real route table (chat + full-page views + plugin
 *  routes). Subscribes to the gateway instance/state and ROUTES_AREA itself;
 *  the voice cap arrives as a prop. ChatView subscribes to its own session
 *  atoms, so streaming never round-trips through the controller. */
export const ChatRoutesSurface = memo(function ChatRoutesSurface({
  actions,
  maxVoiceRecordingSeconds
}: {
  actions: WiringActions
  maxVoiceRecordingSeconds?: number
}) {
  const activeConnectionId = useStore($activeConnectionId)
  const activeGatewayProfile = useStore($activeGatewayProfile)
  const gateway = useStore($gateway)
  const gatewayState = useStore($gatewayState)
  const routeSnapshot = useContributions(ROUTES_AREA)
  const routeContributions = contributedRoutes(routeSnapshot)

  const modelMenuContent = useMemo(
    () =>
      gatewayState === 'open' ? (
        <ModelMenuPanel
          gateway={gateway || undefined}
          onFollowDefaultModel={actions.followDefaultModel}
          onSelectModel={actions.selectModel}
          ownerConnectionId={activeConnectionId || undefined}
          profile={activeGatewayProfile}
          requestGateway={actions.requestGateway}
        />
      ) : null,
    [actions, activeConnectionId, activeGatewayProfile, gateway, gatewayState]
  )

  const reasoningMenuContent = useMemo(
    () =>
      gatewayState === 'open' ? (
        <ReasoningMenuPanel
          gateway={gateway || undefined}
          onSelectModel={actions.selectModel}
          ownerConnectionId={activeConnectionId || undefined}
          profile={activeGatewayProfile}
          requestGateway={actions.requestGateway}
        />
      ) : null,
    [actions, activeConnectionId, activeGatewayProfile, gateway, gatewayState]
  )

  const chatActions = useMemo(() => latestChatActions(actions), [actions])

  const chatView = (
    <ErrorBoundary label="chat">
      <ChatView
        gateway={gateway}
        maxVoiceRecordingSeconds={maxVoiceRecordingSeconds}
        modelMenuContent={modelMenuContent}
        modelOptionsOwnerConnectionId={activeConnectionId || undefined}
        modelOptionsProfile={activeGatewayProfile}
        reasoningMenuContent={reasoningMenuContent}
        requestModelOptionsForOwner={actions.requestGateway}
        {...chatActions}
      />
    </ErrorBoundary>
  )

  // FULL-PAGE views (not chat): a page is not a tab-able surface, so the zone's
  // tab strip stands down while one is showing. That is `paneChrome.headerVeto`
  // on the contribution, not a DOM marker — the `data-zone-no-header` attribute
  // that used to ride this wrapper gated a body double-click toggle that no
  // longer exists, and nothing has read it since.
  const navigate = useNavigate()

  const page = (view: ReactNode, title?: string) => (
    <div className="flex h-full w-full flex-col min-h-0 overflow-hidden bg-[var(--beam-surface-elevated,#151412)]">
      <div className="h-9 px-3.5 bg-[var(--beam-surface-sidebar,#1d1b18)] border-b border-[var(--beam-border-hairline,rgba(242,237,228,0.08))] flex items-center justify-between shrink-0 select-none z-10">
        <button
          aria-label="Back to Chat"
          className="flex items-center gap-1.5 px-2 py-1 rounded text-xs font-medium text-[var(--beam-text-secondary,#a89f92)] hover:text-[var(--beam-text-primary,#f2ede4)] hover:bg-[rgba(242,237,228,0.06)] transition-colors cursor-pointer"
          onClick={() => navigate('/')}
        >
          <Codicon name="arrow-left" size="13px" />
          <span>← Back to Chat</span>
        </button>
        {title && (
          <span className="text-xs font-semibold tracking-wide text-[var(--beam-text-primary,#f2ede4)]">{title}</span>
        )}
        <div className="w-16" />
      </div>
      <div className="flex-1 min-h-0 overflow-hidden">
        <ErrorBoundary label={title ?? 'page'}>
          <Suspense fallback={null}>{view}</Suspense>
        </ErrorBoundary>
      </div>
    </div>
  )

  return (
    <Routes>
      <Route element={chatView} index />
      <Route element={chatView} path=":sessionId" />
      <Route
        element={page(<CapabilitiesView setStatusbarItemGroup={setStatusbarItemGroup} />, 'Capabilities')}
        path="capabilities"
      />
      <Route
        element={page(<MessagingView setStatusbarItemGroup={setStatusbarItemGroup} />, 'Messaging')}
        path="messaging"
      />
      <Route
        element={page(<ArtifactsView setStatusbarItemGroup={setStatusbarItemGroup} />, 'Artifacts')}
        path="artifacts"
      />
      <Route element={page(<BeamStoreRoomPane />, 'Store room (Drive)')} path="drive" />
      <Route element={page(<BeamStoreRoomPane />, 'Store room (Drive)')} path="files" />
      <Route element={page(<BeamStoreRoomPane />, 'Store room (Drive)')} path="storeroom" />{' '}
      <Route element={page(<BeamWorkPane />, 'Work')} path="work" />
      <Route element={page(<BeamCalendarPane />, 'Calendar')} path="calendar" />
      <Route element={page(<OfficePackPane focusApp="write" />, 'Write')} path="write" />
      <Route element={page(<OfficePackPane focusApp="sheets" />, 'Sheets')} path="sheets" />
      <Route element={page(<OfficePackPane focusApp="slides" />, 'Slides')} path="slides" />
      <Route element={<BotsRedirect />} path="bots" />
      <Route element={page(<OfficePackPaneRoute />, 'Office')} path="office/:appId" />
      <Route element={page(<WorkspaceHubPane />, 'Workspace')} path="workspace" />
      <Route element={null} path="agents" />
      <Route element={null} path="command-center" />
      <Route element={null} path="cron" />
      <Route element={null} path="profiles" />
      <Route element={null} path="settings" />
      <Route element={null} path="starmap" />
      <Route element={null} path="webhooks" />
      {/* Registry-contributed pages (core features + plugins) render in the
          workspace pane like any built-in view — behind the same blast wall
          as every other contribution mount. */}
      {routeContributions.map(route => (
        <Route
          element={page(
            <ContribBoundary id={route.key}>
              <ContribRender render={route.render} />
            </ContribBoundary>
          )}
          key={route.key}
          path={route.path.slice(1)}
        />
      ))}
      <Route element={<Navigate replace to={NEW_CHAT_ROUTE} />} path="new" />
      <Route element={<LegacySessionRedirect />} path="sessions/:sessionId" />
      <Route element={<Navigate replace to={NEW_CHAT_ROUTE} />} path="*" />
    </Routes>
  )
})
