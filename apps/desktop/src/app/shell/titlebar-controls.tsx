import { compactNumber } from '@beam/shared'
import { useStore } from '@nanostores/react'
import { type ComponentProps, type MouseEvent, type ReactNode, useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'

import { hudTargetSessionId } from '@/app/hud/handoff'
import { toggleTerminalPane } from '@/app/right-sidebar/terminal/reveal-focus'
import { toggleLayoutEditMode } from '@/components/pane-shell/edit-mode'
import { $paneVisible, resetLayoutTree } from '@/components/pane-shell/tree/store'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger
} from '@/components/ui/dropdown-menu'
import { Tip, TipKeybindLabel } from '@/components/ui/tooltip'
import { Slot } from '@/contrib/react/slot'
import { useContributions } from '@/contrib/react/use-contributions'
import { useI18n } from '@/i18n'
import { triggerHaptic } from '@/lib/haptics'
import { formatModifierToken } from '@/lib/keybinds/combo'
import { cn } from '@/lib/utils'
import { recordAction } from '@/store/desktop-metrics'
import { $interfaceMode, shownInMode, type Tiered } from '@/store/interface-mode'
import {
  $fileBrowserOpen,
  $leftSideOpen,
  $panesFlipped,
  toggleLeftSide,
  togglePanesFlipped,
  toggleRightSide
} from '@/store/layout'
import { toggleBrowserTab } from '@/store/preview'
import { $newChatProfile } from '@/store/profile'
import { $unreadSessionCount } from '@/store/session-dot-state'
import { $titlebarAppActionsSide, TITLEBAR_FIXED_TOOLS } from '@/store/titlebar-app-actions'

import { $botsSidebarOpen } from '../chat/sidebar'
import {
  appViewForPath,
  BOTS_ROUTE,
  CALENDAR_ROUTE,
  DRIVE_ROUTE,
  hidesFixedTitlebarClusters,
  isOverlayView,
  navigateToWorkspacePage,
  NEW_CHAT_ROUTE,
  SHEETS_ROUTE,
  SLIDES_ROUTE,
  WORK_ROUTE,
  WORKSPACE_ROUTE,
  WRITE_ROUTE
} from '../routes'

import {
  TITLEBAR_CHROME_CHANGED_EVENT,
  TITLEBAR_ICON_BADGE_SCALE,
  titlebarButtonClass,
  titlebarCaptionDividerClass,
  titlebarIconSizeCss,
  titlebarToolClusterClass
} from './titlebar'
import { TitlebarIcon } from './titlebar-icon'

export interface TitlebarTool extends Tiered {
  id: string
  label: string
  active?: boolean
  className?: string
  disabled?: boolean
  hidden?: boolean
  href?: string
  icon: ReactNode
  onSelect?: (event?: MouseEvent) => void
  /** Keybind action id — when set, the tooltip shows the label + keybind hint. */
  actionId?: string
  /** Overlay count on the glyph (unread sessions). Hidden when 0/undefined. */
  badge?: number
  title?: string
  to?: string
  /** Durable `data-tour` handle. Tools are addressed by icon and translated
   *  label otherwise, and neither survives a theme or a locale change. */
  tour?: string
}

export type TitlebarToolSide = 'left' | 'right'
export type SetTitlebarToolGroup = (id: string, tools: readonly TitlebarTool[], side?: TitlebarToolSide) => void

interface TitlebarControlsProps extends ComponentProps<'div'> {
  leftTools?: readonly TitlebarTool[]
  tools?: readonly TitlebarTool[]
  onOpenSettings: () => void
  /** Draw the tools ↔ OS-captions rule on Windows/Linux/WSLg. */
  captionDivider?: boolean
}

/**
 * The layout button's glyph. Morphs into its composite reset form — the
 * layout icon wearing a small counter-clockwise arrow badge ("layout, back
 * to how it was") — ONLY while the pointer is on the button AND ⌘/Ctrl is
 * held: hover gates via CSS (`group/tool` on the button), the modifier via
 * the window listener. Pressing the modifier elsewhere changes nothing.
 */
function LayoutGlyph({ modHeld }: { modHeld: boolean }) {
  return (
    <>
      <span className={cn('inline-flex', modHeld && 'group-hover/tool:hidden')}>
        <TitlebarIcon name="layout" />
      </span>
      <span className={cn('relative hidden', modHeld && 'group-hover/tool:inline-flex')}>
        <TitlebarIcon name="layout" />
        <span className="absolute -bottom-1 -right-1.5 grid place-items-center rounded-full bg-(--ui-bg-chrome) p-px">
          <TitlebarIcon className="-scale-x-100" name="refresh" size={titlebarIconSizeCss(TITLEBAR_ICON_BADGE_SCALE)} />
        </span>
      </span>
    </>
  )
}

/** Overlay count on a titlebar glyph. Hidden when count is 0/undefined. */
function withCountBadge(icon: ReactNode, count: number | undefined): ReactNode {
  if (!count) {
    return icon
  }

  return (
    <span className="relative inline-flex">
      {icon}
      <span className="pointer-events-none absolute -top-2.5 -right-1.5 z-1">
        <Badge aria-hidden size="overlay" variant="solid">
          {compactNumber(count)}
        </Badge>
      </span>
    </span>
  )
}

/** Live ⌘/Ctrl tracking — mod-click affordances telegraph themselves (the
 *  layout button morphs into its reset form while the modifier is down). */
function useModifierHeld(): boolean {
  const [held, setHeld] = useState(false)

  useEffect(() => {
    const sync = (event: KeyboardEvent) => setHeld(event.metaKey || event.ctrlKey)
    const clear = () => setHeld(false)

    window.addEventListener('keydown', sync)
    window.addEventListener('keyup', sync)
    window.addEventListener('blur', clear)

    return () => {
      window.removeEventListener('keydown', sync)
      window.removeEventListener('keyup', sync)
      window.removeEventListener('blur', clear)
    }
  }, [])

  return held
}

export function TitlebarControls({
  captionDivider = false,
  leftTools = [],
  tools = [],
  onOpenSettings
}: TitlebarControlsProps) {
  const { t } = useI18n()
  const navigate = useNavigate()
  const location = useLocation()
  const modHeld = useModifierHeld()
  const fileBrowserOpen = useStore($fileBrowserOpen)
  const leftSideOpen = useStore($leftSideOpen)
  const panesFlipped = useStore($panesFlipped)
  const unreadCount = useStore($unreadSessionCount)
  const appActionsSide = useStore($titlebarAppActionsSide)
  const interfaceMode = useStore($interfaceMode)
  const botsPaneVisible = useStore($paneVisible('beam-bots:pane'))
  const botsSidebarOpen = useStore($botsSidebarOpen)
  const unreadBadge = unreadCount > 0 ? unreadCount : undefined
  const unreadHint = unreadBadge ? ` · ${t.titlebar.unreadSessions(unreadBadge)}` : ''
  // One filter for every cluster: a tool's own `hidden`, then the mode's tier.
  const shown = shownInMode(interfaceMode)
  const visibleTool = (tool: TitlebarTool) => !tool.hidden && shown(tool)

  // `titleBar.*` slot content is mount-scoped — a page's <Contribute> registers
  // only while that surface is up — so a non-empty area means a page is
  // actively projecting chrome into the band right now.
  const titleBarLeft = useContributions('titleBar.left')
  const titleBarRight = useContributions('titleBar.right')
  const pageOwnsTitlebar = titleBarLeft.length + titleBarRight.length > 0

  // POSITIONAL toggles: each button shows/hides everything on its physical
  // side of the main zone (the layout tree collapses the whole side), so they
  // stay correct through flips and rearranges. Both edges resolve their column
  // from the live tree (see toggleLeftSide / toggleRightSide) — the browser
  // column, the sessions column, whatever is physically left / right. Never an
  // active highlight — plain show/hide affordances.
  const leftEdge = { open: leftSideOpen, toggle: toggleLeftSide }
  const rightEdge = { open: fileBrowserOpen, toggle: toggleRightSide }
  const leftLabel = leftEdge.open ? t.titlebar.hideSidebar : t.titlebar.showSidebar
  const rightLabel = rightEdge.open ? t.titlebar.hideRightSidebar : t.titlebar.showRightSidebar

  const sidebarTool: TitlebarTool = {
    ...TITLEBAR_FIXED_TOOLS.sidebar,
    actionId: 'view.toggleSidebar',
    badge: panesFlipped ? undefined : unreadBadge,
    icon: <TitlebarIcon name="layout-sidebar-left" />,
    id: 'sidebar',
    label: `${leftLabel}${panesFlipped ? '' : unreadHint}`,
    onSelect: () => {
      triggerHaptic('tap')
      leftEdge.toggle()
    }
  }

  const flipTool: TitlebarTool = {
    ...TITLEBAR_FIXED_TOOLS['flip-panes'],
    actionId: 'view.flipPanes',
    icon: <TitlebarIcon name="arrow-swap" />,
    id: 'flip-panes',
    label: t.titlebar.swapSidebarSides,
    onSelect: () => {
      triggerHaptic('tap')
      togglePanesFlipped()
    }
  }

  const rightSidebarTool: TitlebarTool = {
    ...TITLEBAR_FIXED_TOOLS['right-sidebar'],
    actionId: 'view.toggleRightSidebar',
    badge: panesFlipped ? unreadBadge : undefined,
    icon: <TitlebarIcon name="layout-sidebar-right" />,
    id: 'right-sidebar',
    label: `${rightLabel}${panesFlipped ? unreadHint : ''}`,
    onSelect: () => {
      triggerHaptic('tap')
      rightEdge.toggle()
    },
    tour: 'right-pane-toggle'
  }

  const browserTool: TitlebarTool = {
    actionId: 'view.showBrowser',
    icon: <TitlebarIcon name="globe" />,
    id: 'browser',
    label: 'Open Browser',
    title: 'Open Browser',
    onSelect: () => {
      triggerHaptic('tap')
      toggleBrowserTab()
    }
  }

  const view = appViewForPath(location.pathname)
  const primaryModifierKey = formatModifierToken('primary')

  // Clean, uncluttered system tools for Beam sovereign shell.
  const systemTools: TitlebarTool[] = [
    browserTool,
    {
      ...TITLEBAR_FIXED_TOOLS.settings,
      actionId: 'nav.settings',
      icon: <TitlebarIcon name="settings-gear" />,
      id: 'settings',
      label: t.titlebar.openSettings,
      onSelect: () => {
        triggerHaptic('open')
        onOpenSettings()
      }
    },
    {
      ...TITLEBAR_FIXED_TOOLS.layout,
      className: 'group/tool',
      icon: <LayoutGlyph modHeld={modHeld} />,
      id: 'layout',
      label: t.titlebar.layoutEditor,
      onSelect: (e?: MouseEvent<Element>) => {
        if (e && (e.metaKey || e.ctrlKey)) {
          triggerHaptic('submit')
          resetLayoutTree()
        } else {
          triggerHaptic('open')
          toggleLayoutEditMode()
        }
      },
      title: t.titlebar.layoutEditorTitle(primaryModifierKey)
    },
    {
      ...TITLEBAR_FIXED_TOOLS.hud,
      actionId: 'view.hud',
      active: String(view) === 'hud',
      icon: <TitlebarIcon name="layout-statusbar" />,
      id: 'hud',
      label: t.titlebar.enterHud,
      onSelect: () => {
        triggerHaptic('tap')
        const targetSessionId = hudTargetSessionId()
        navigate(targetSessionId ? `/hud/${targetSessionId}` : '/hud')
      }
    }
  ]

  // Route changes can replace measured clusters without resizing the panels.
  useEffect(() => {
    window.dispatchEvent(new CustomEvent(TITLEBAR_CHROME_CHANGED_EVENT))
  }, [location.pathname, pageOwnsTitlebar])

  // Overlays own the window. These clusters are `fixed` at a higher z-index
  // than the overlay card, so they'd otherwise bleed over it — hide them (and
  // the nested titleBar slots) and let the overlay's own chrome take over.
  if (isOverlayView(view)) {
    return null
  }

  const leftClusterClass = cn(
    titlebarToolClusterClass,
    'left-(--titlebar-controls-left) top-(--titlebar-controls-top) translate-y-(--titlebar-controls-y-nudge)'
  )

  // A contributed full page (`extension`) yields the fixed clusters only while
  // it actually projects chrome into the band — page-mounted `titleBar.*` slots
  // like kanban's board switcher. A page that mounts no titlebar chrome keeps
  // the app's controls; an empty claim would leave a bare strip on every plugin
  // route. Contributed `titleBar.tools` items keep rendering here too, so a
  // chrome-owning page never silently drops a registered item.
  if (hidesFixedTitlebarClusters(view) && pageOwnsTitlebar) {
    const pageTools = [...leftTools, ...tools].filter(visibleTool)

    // Both markers are required even when a page contributes to only one side.
    return (
      <>
        <div className={leftClusterClass} data-titlebar-cluster="left">
          {pageTools.map(tool => (
            <TitlebarToolButton key={tool.id} navigate={navigate} tool={tool} />
          ))}
          <Slot area="titleBar.left" />
        </div>
        <div
          className={cn(titlebarToolClusterClass, 'right-(--titlebar-tools-right) top-(--titlebar-controls-top)')}
          data-titlebar-cluster="right"
        >
          <Slot area="titleBar.right" />
        </div>
      </>
    )
  }

  const newRunTool: TitlebarTool = {
    actionId: 'session.new',
    icon: <TitlebarIcon name="add" />,
    id: 'new-run',
    label: 'New run',
    title: 'New run (Ctrl+N)',
    onSelect: () => {
      triggerHaptic('tap')
      $newChatProfile.set(null)
      navigate(NEW_CHAT_ROUTE)
    }
  }

  const botsShowing = botsSidebarOpen || botsPaneVisible

  const toggleBotsRoster = () => {
    triggerHaptic('tap')
    $botsSidebarOpen.set(!$botsSidebarOpen.get())

    if (location.pathname === BOTS_ROUTE) {
      navigate(NEW_CHAT_ROUTE)
    }
  }

  const botsTool: TitlebarTool = {
    actionId: 'view.showBots',
    icon: <TitlebarIcon name="hubot" />,
    id: 'bots-toggle',
    label: 'Bots',
    title: 'Bots Roster',
    active: botsShowing,
    onSelect: toggleBotsRoster
  }

  const visibleLeftTools = (
    appActionsSide === 'left'
      ? [sidebarTool, newRunTool, botsTool, ...systemTools, ...leftTools]
      : [sidebarTool, newRunTool, botsTool, ...leftTools]
  ).filter(visibleTool)

  const visibleSystemTools = appActionsSide === 'right' ? systemTools.filter(visibleTool) : []
  const visiblePaneTools = tools.filter(visibleTool)
  const visibleRightFixedTools = [rightSidebarTool].filter(visibleTool)

  return (
    <>
      <div aria-label={t.shell.windowControls} className={leftClusterClass} data-titlebar-cluster="left">
        {/* BEAM Desktop Titlebar Menus */}
        <div className="flex items-center gap-1 pl-1 text-[12px] font-normal text-(--beam-text-secondary) [-webkit-app-region:no-drag]">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button className="px-2 py-0.5 rounded hover:bg-[rgba(255,255,255,0.06)] hover:text-(--beam-text-primary) transition-colors font-medium">
                BEAM
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-52">
              <DropdownMenuItem
                onClick={() => {
                  $newChatProfile.set(null)
                  navigate(NEW_CHAT_ROUTE)
                }}
              >
                New run
              </DropdownMenuItem>
              <DropdownMenuItem onClick={toggleBotsRoster}>Bots Roster</DropdownMenuItem>
              <DropdownMenuItem onClick={() => onOpenSettings()}>Settings...</DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                onClick={() => (window as any).beamDesktop?.windowControls?.close?.() ?? window.close()}
              >
                Quit
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>

          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button className="px-2 py-0.5 rounded hover:bg-[rgba(255,255,255,0.06)] hover:text-(--beam-text-primary) transition-colors font-medium">
                Workspace
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-64">
              <DropdownMenuItem onClick={() => navigateToWorkspacePage(navigate, WORKSPACE_ROUTE)}>
                Open Workspace Hub
              </DropdownMenuItem>
              <DropdownMenuItem
                onClick={() => {
                  const dt = (window as any).beamDesktop

                  if (dt?.openWorkspaceWindow) {
                    dt.openWorkspaceWindow()
                  } else {
                    window.open('#/workspace', '_blank', 'width=1280,height=850')
                  }
                }}
              >
                Open in Separate Window
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem onClick={() => navigateToWorkspacePage(navigate, WORK_ROUTE)}>
                #4 BEAM Work
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => navigateToWorkspacePage(navigate, CALENDAR_ROUTE)}>
                #5 BEAM Calendar
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => navigateToWorkspacePage(navigate, WRITE_ROUTE)}>
                #6 BEAM Write
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => navigateToWorkspacePage(navigate, SHEETS_ROUTE)}>
                #7 BEAM Sheets
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => navigateToWorkspacePage(navigate, SLIDES_ROUTE)}>
                #8 BEAM Slides
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => navigateToWorkspacePage(navigate, DRIVE_ROUTE)}>
                #9 BEAM Store room
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>

          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button className="px-2 py-0.5 rounded hover:bg-[rgba(255,255,255,0.06)] hover:text-(--beam-text-primary) transition-colors font-medium">
                View
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-52">
              <DropdownMenuItem onClick={() => toggleLeftSide()}>Toggle Left Sidebar</DropdownMenuItem>
              <DropdownMenuItem onClick={() => toggleBrowserTab()}>Toggle Browser</DropdownMenuItem>
              <DropdownMenuItem onClick={toggleBotsRoster}>Toggle Bots</DropdownMenuItem>
              <DropdownMenuItem onClick={() => toggleTerminalPane()}>Open Terminal</DropdownMenuItem>
              <DropdownMenuItem onClick={() => toggleRightSide()}>Toggle Right Panel</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>

          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button className="px-2 py-0.5 rounded hover:bg-[rgba(255,255,255,0.06)] hover:text-(--beam-text-primary) transition-colors font-medium">
                Window
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-56">
              <DropdownMenuItem onClick={() => (window as any).beamDesktop?.openWindow?.()}>
                New Window
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => (window as any).beamDesktop?.openWorkspaceWindow?.()}>
                New Workspace Window
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem onClick={() => (window as any).beamDesktop?.windowControls?.minimize?.()}>
                Minimize
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => (window as any).beamDesktop?.windowControls?.toggleMaximize?.()}>
                Maximize / Restore
              </DropdownMenuItem>
              <DropdownMenuItem
                onClick={() => (window as any).beamDesktop?.windowControls?.close?.() ?? window.close()}
              >
                Close Window
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>

        {visibleLeftTools.map(tool => (
          <TitlebarToolButton key={tool.id} navigate={navigate} tool={tool} />
        ))}
        <Slot area="titleBar.left" />
        <Slot area="titleBar.center" />
      </div>

      {visiblePaneTools.length > 0 && (
        <div
          aria-label={t.shell.appControls}
          className={cn(
            titlebarToolClusterClass,
            'top-[calc(var(--titlebar-controls-top)+var(--right-rail-top-inset,0px))] right-[calc(var(--titlebar-tools-right)+var(--shell-preview-toolbar-gap,0))]'
          )}
        >
          {visiblePaneTools.map(tool => (
            <TitlebarToolButton key={tool.id} navigate={navigate} tool={tool} />
          ))}
        </div>
      )}

      <div
        aria-label={t.shell.appControls}
        className={cn(titlebarToolClusterClass, 'right-(--titlebar-tools-right) top-(--titlebar-controls-top)')}
        data-titlebar-cluster="right"
      >
        {visibleSystemTools.map(tool => (
          <TitlebarToolButton key={tool.id} navigate={navigate} tool={tool} />
        ))}
        {visibleRightFixedTools.map(tool => (
          <TitlebarToolButton key={tool.id} navigate={navigate} tool={tool} />
        ))}
        <Slot area="titleBar.right" />
        {captionDivider && (
          <span aria-hidden="true" className={titlebarCaptionDividerClass} data-titlebar-caption-divider="" />
        )}
      </div>
    </>
  )
}

function TitlebarToolButton({ navigate, tool }: { navigate: ReturnType<typeof useNavigate>; tool: TitlebarTool }) {
  // Titlebar actions never show an active background — state reads from the
  // icon itself (e.g. the mute/unmute glyph). aria-pressed still carries it
  // for a11y.
  const className = cn(titlebarButtonClass, 'bg-transparent select-none', tool.className)

  const tooltipLabel = tool.actionId ? (
    <TipKeybindLabel actionId={tool.actionId} text={tool.title ?? tool.label} />
  ) : (
    (tool.title ?? tool.label)
  )

  if (tool.href) {
    return (
      <Tip label={tooltipLabel} placement="toolbar">
        <Button asChild className={className} size="icon-titlebar" variant="ghost">
          <a
            aria-label={tool.label}
            data-tour={tool.tour}
            href={tool.href}
            onPointerDown={event => event.stopPropagation()}
            rel="noreferrer"
            target="_blank"
          >
            {withCountBadge(tool.icon, tool.badge)}
          </a>
        </Button>
      </Tip>
    )
  }

  return (
    <Tip label={tooltipLabel} placement="toolbar">
      <Button
        aria-label={tool.label}
        aria-pressed={tool.active ?? undefined}
        className={className}
        data-tour={tool.tour}
        disabled={tool.disabled}
        onClick={event => {
          if (tool.actionId) {
            recordAction(tool.actionId, 'click')
          }

          if (tool.to) {
            navigate(tool.to)
          }

          tool.onSelect?.(event)
        }}
        onPointerDown={event => event.stopPropagation()}
        size="icon-titlebar"
        type="button"
        variant="ghost"
      >
        {withCountBadge(tool.icon, tool.badge)}
      </Button>
    </Tip>
  )
}
