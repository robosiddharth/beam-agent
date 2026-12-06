/**
 * ROUTE (PAGE) TILES — a full-page view rendered as a layout-tree pane BESIDE
 * the main thread, the page analog of session tiles. Built-in pages
 * (Capabilities / Messaging / Artifacts) render their view; plugin pages render
 * their `ROUTES_AREA` contribution. Lifecycle mirrors session tiles:
 * `openRouteTile(path)` -> `watchRouteTiles` registers a pane docked beside
 * main -> tree adoption lands it on the chosen edge; closing removes it.
 */

import { lazy, type ReactNode, Suspense } from 'react'

import { ContribBoundary, ContribRender } from '@/contrib/react/boundary'
import { useContributions } from '@/contrib/react/use-contributions'
import { $routeTiles, closeRouteTile, type RouteTile } from '@/store/route-tiles'

import {
  $routesVersion,
  AGENTS_ROUTE,
  ARTIFACTS_ROUTE,
  CALENDAR_ROUTE,
  CAPABILITIES_ROUTE,
  contributedRoutes,
  CRON_ROUTE,
  DRIVE_ROUTE,
  FILES_ROUTE,
  MESSAGING_ROUTE,
  ROUTES_AREA,
  SETTINGS_ROUTE,
  SHEETS_ROUTE,
  SLIDES_ROUTE,
  WORK_ROUTE,
  WORKSPACE_ROUTE,
  WRITE_ROUTE
} from '../routes'

import { paneMirror } from './pane-mirror'

const CapabilitiesView = lazy(async () => ({ default: (await import('../capabilities')).CapabilitiesView }))
const MessagingView = lazy(async () => ({ default: (await import('../messaging')).MessagingView }))
const ArtifactsView = lazy(async () => ({ default: (await import('../artifacts')).ArtifactsView }))
const WorkspaceHubPane = lazy(async () => ({
  default: (await import('../workspace/workspace-hub-pane')).WorkspaceHubPane
}))
const BeamStoreRoomPane = lazy(async () => ({
  default: (await import('../files/beam-storeroom-pane')).BeamStoreRoomPane
}))
const BeamWorkPane = lazy(async () => ({ default: (await import('../workspace/beam-work-pane')).BeamWorkPane }))
const BeamCalendarPane = lazy(async () => ({
  default: (await import('../workspace/beam-calendar-pane')).BeamCalendarPane
}))
const OfficePackPane = lazy(async () => ({ default: (await import('../office/office-pack-pane')).OfficePackPane }))
const CronView = lazy(async () => ({ default: (await import('../cron')).CronView }))
const SettingsView = lazy(async () => ({ default: (await import('../settings')).SettingsView }))
const AgentsView = lazy(async () => ({ default: (await import('../agents')).AgentsView }))

// Built-in page views + their pane titles, keyed by route.
const BUILTIN_PAGES: Record<string, { render: () => ReactNode; title: string }> = {
  [ARTIFACTS_ROUTE]: { render: () => <ArtifactsView />, title: 'Artifacts' },
  [MESSAGING_ROUTE]: { render: () => <MessagingView />, title: 'Messaging' },
  [CAPABILITIES_ROUTE]: { render: () => <CapabilitiesView />, title: 'Capabilities' },
  [WORKSPACE_ROUTE]: { render: () => <WorkspaceHubPane />, title: 'Workspace' },
  [DRIVE_ROUTE]: { render: () => <BeamStoreRoomPane />, title: 'Drive' },
  [FILES_ROUTE]: { render: () => <BeamStoreRoomPane />, title: 'Drive' },
  [WORK_ROUTE]: { render: () => <BeamWorkPane />, title: 'Work' },
  [CALENDAR_ROUTE]: { render: () => <BeamCalendarPane />, title: 'Calendar' },
  [WRITE_ROUTE]: { render: () => <OfficePackPane focusApp="write" />, title: 'Write' },
  [SHEETS_ROUTE]: { render: () => <OfficePackPane focusApp="sheets" />, title: 'Sheets' },
  [SLIDES_ROUTE]: { render: () => <OfficePackPane focusApp="slides" />, title: 'Slides' },
  [CRON_ROUTE]: { render: () => <CronView onClose={() => closeRouteTile(CRON_ROUTE)} />, title: 'Automations' },
  [SETTINGS_ROUTE]: {
    render: () => <SettingsView onClose={() => closeRouteTile(SETTINGS_ROUTE)} />,
    title: 'Settings'
  },
  [AGENTS_ROUTE]: { render: () => <AgentsView onClose={() => closeRouteTile(AGENTS_ROUTE)} />, title: 'Agents' }
}

/** Humanize a route path into a tab title: `/my-atlas` → `My Atlas`. */
const humanizePath = (path: string): string =>
  path
    .replace(/^\/+/, '')
    .split(/[/-]/)
    .filter(Boolean)
    .map(word => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ') || path

/** Title for a route tile: the built-in name, the contribution's own `title`,
 *  else a humanized path — never the internal `${source}:${id}` key. */
function routeTitle(path: string): string {
  if (BUILTIN_PAGES[path]) {
    return BUILTIN_PAGES[path].title
  }

  if (path.startsWith('/office/')) {
    const app = path.slice('/office/'.length)

    return app.charAt(0).toUpperCase() + app.slice(1)
  }

  return contributedRoutes().find(r => r.path === path)?.title ?? humanizePath(path)
}

export function RouteTilePane({ path }: { path: string }) {
  const contributions = useContributions(ROUTES_AREA)

  if (path.startsWith('/office/')) {
    const appId = path.slice('/office/'.length)

    return (
      <ContribBoundary id={path}>
        <Suspense fallback={null}>
          <OfficePackPane focusApp={appId} />
        </Suspense>
      </ContribBoundary>
    )
  }

  const builtin = BUILTIN_PAGES[path]

  // Subscribe so a plugin page tile appears the moment its route registers.
  // The snapshot feeds the lookup: under React Compiler an independently
  // called contributedRoutes() can stay memoized across that registration.
  const contrib = builtin ? null : contributedRoutes(contributions).find(r => r.path === path)

  if (builtin) {
    return (
      <ContribBoundary id={path}>
        <Suspense fallback={null}>
          <ContribRender render={builtin.render} />
        </Suspense>
      </ContribBoundary>
    )
  }

  if (contrib) {
    return (
      <ContribBoundary id={path}>
        <ContribRender render={contrib.render} />
      </ContribBoundary>
    )
  }

  return (
    <div className="grid h-full place-items-center font-mono text-[11px] text-(--ui-text-quaternary)">
      no page at {path}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Route tile -> pane contribution sync (call once from the app root).
// ---------------------------------------------------------------------------

/** Keep pane contributions mirroring `$routeTiles`. Call once from the root. */
export const watchRouteTiles = paneMirror<RouteTile>({
  source: $routeTiles,
  // A tile restored before its plugin route registers must pick up the
  // contribution's title once it lands, not keep the humanized-path fallback.
  also: [$routesVersion],
  key: t => t.path,
  prefix: 'route-tile',
  dir: t => t.dir,
  minWidth: '22rem',
  title: routeTitle,
  render: path => <RouteTilePane path={path} />,
  close: closeRouteTile
})
