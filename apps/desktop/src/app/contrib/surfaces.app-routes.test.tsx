import { act, cleanup, render, screen } from '@testing-library/react'
import { atom } from 'nanostores'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { APP_ROUTES, isOverlayView } from '../routes'

import { ChatRoutesSurface } from './surfaces'
import type { WiringActions } from './types'

vi.mock('@/contrib/react/use-contributions', () => ({ useContributions: vi.fn() }))
vi.mock('@/store/connections', () => ({ $activeConnectionId: atom('local') }))
vi.mock('@/store/gateway', () => ({ $gateway: atom<unknown>(null) }))
vi.mock('@/store/profile', () => ({ $activeGatewayProfile: atom('default') }))
vi.mock('@/store/session', () => ({
  $freshDraftReady: atom(false),
  $gatewayState: atom('open')
}))
vi.mock('../chat', () => ({ ChatView: () => <div data-testid="chat-view" /> }))
vi.mock('../capabilities', () => ({ CapabilitiesView: () => <div data-testid="capabilities" /> }))
vi.mock('../messaging', () => ({ MessagingView: () => <div data-testid="messaging" /> }))
vi.mock('../artifacts', () => ({ ArtifactsView: () => <div data-testid="artifacts" /> }))
vi.mock('../files/beam-storeroom-pane', () => ({ BeamStoreRoomPane: () => <div data-testid="drive" /> }))
vi.mock('../workspace/beam-work-pane', () => ({ BeamWorkPane: () => <div data-testid="work" /> }))
vi.mock('../workspace/beam-calendar-pane', () => ({ BeamCalendarPane: () => <div data-testid="calendar" /> }))
vi.mock('../workspace/workspace-hub-pane', () => ({ WorkspaceHubPane: () => <div data-testid="workspace" /> }))
vi.mock('../office/office-pack-pane', () => ({
  OfficePackPane: ({ focusApp }: { focusApp: string }) => <div data-testid={focusApp} />
}))
vi.mock('../chat/sidebar', () => ({ ChatSidebar: () => null }))
vi.mock('../right-sidebar/terminal/chrome', () => ({ TerminalPaneChrome: () => null }))
vi.mock('../shell/hooks/use-status-snapshot', () => ({ useStatusSnapshot: () => ({}) }))
vi.mock('../shell/hooks/use-statusbar-items', () => ({
  useStatusbarItems: () => ({ leftStatusbarItems: [], statusbarItems: [] })
}))
vi.mock('../shell/statusbar-controls', () => ({ StatusbarControls: () => null }))
vi.mock('./latest-actions', () => ({ latestChatActions: () => ({}), latestSidebarActions: () => ({}) }))
vi.mock('./panes', () => ({ setStatusbarItemGroup: vi.fn(), useStatusbarContributions: () => [] }))
vi.mock('../shell/model-menu-panel', () => ({ ModelMenuPanel: () => null }))
vi.mock('../shell/reasoning-menu-panel', () => ({ ReasoningMenuPanel: () => null }))

afterEach(cleanup)

// The route table (`APP_ROUTES`) and the `<Route>` list are kept by hand in two
// files. A workspace page whose path is missing from the `<Route>` list matches
// `:sessionId`, so the app opens a chat for a session named after the page.
// Overlays are exempt: they are modal cards over whatever the shell shows.
describe('ChatRoutesSurface and APP_ROUTES', () => {
  const pages = APP_ROUTES.filter(route => route.view !== 'chat' && !isOverlayView(route.view))

  it.each(pages)('$path has its own route and never opens as a session', async ({ path, view }) => {
    const actions = { getGateway: () => null } as unknown as WiringActions

    await act(async () => {
      render(
        <MemoryRouter initialEntries={[path]}>
          <ChatRoutesSurface actions={actions} />
        </MemoryRouter>
      )
    })

    // Bots opens a side pane. All other pages must finish lazy loading their own view.
    if (view !== 'bots') {
      await screen.findByTestId(view)
    }

    expect(screen.queryByTestId('chat-view')).toBeNull()
  })
})
