import { memo } from 'react'
import { useLocation, useNavigate } from 'react-router'

import {
  AGENTS_ROUTE,
  CAPABILITIES_ROUTE,
  CRON_ROUTE,
  MESSAGING_ROUTE,
  NEW_CHAT_ROUTE,
  SETTINGS_ROUTE,
  WORKSPACE_ROUTE
} from '@/app/routes'
import { Codicon } from '@/components/ui/codicon'
import { Tip } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'
import { toggleBrowserTab } from '@/store/preview'

interface RailDestination {
  id: string
  label: string
  route?: string
  icon: string
  shortcut?: string
  action?: () => void
}

const RAIL_DESTINATIONS: RailDestination[] = [
  {
    id: 'runs',
    label: 'Runs',
    route: NEW_CHAT_ROUTE,
    icon: 'play',
    shortcut: 'Ctrl+1'
  },
  {
    id: 'browser',
    label: 'Browser',
    icon: 'globe',
    shortcut: 'Ctrl+L',
    action: () => toggleBrowserTab()
  },
  {
    id: 'agents',
    label: 'Agents',
    route: AGENTS_ROUTE,
    icon: 'hubot'
  },
  {
    id: 'channels',
    label: 'Channels',
    route: MESSAGING_ROUTE,
    icon: 'comment-discussion'
  },
  {
    id: 'library',
    label: 'Library',
    route: CAPABILITIES_ROUTE,
    icon: 'library'
  },
  {
    id: 'schedules',
    label: 'Schedules',
    route: CRON_ROUTE,
    icon: 'watch'
  },
  {
    id: 'office',
    label: 'Pixel Office',
    route: '/office',
    icon: 'organization'
  },
  {
    id: 'workspace',
    label: 'Workspace',
    route: WORKSPACE_ROUTE,
    icon: 'briefcase',
    shortcut: 'Ctrl+Shift+W'
  }
]

export const BeamIconRail = memo(function BeamIconRail() {
  const location = useLocation()
  const navigate = useNavigate()
  const pathname = location.pathname

  const isCurrent = (dest: RailDestination) => {
    if (dest.id === 'runs') {
      return pathname === '/' || pathname.startsWith('/session')
    }

    if (!dest.route) {
      return false
    }

    return pathname.startsWith(dest.route)
  }

  return (
    <aside
      aria-label="Beam Instrument Rail"
      className={cn(
        'relative flex h-full w-[56px] min-w-[56px] max-w-[56px] flex-col items-center justify-between',
        'border-r border-[var(--beam-border-hairline,rgba(242,237,228,0.08))]',
        'bg-[var(--beam-surface-sidebar,#1d1b18)] select-none z-20 py-2.5'
      )}
      data-slot="beam-icon-rail"
    >
      {/* Top brand emblem & drag region */}
      <div className="flex w-full flex-col items-center gap-4">
        <div
          className="flex h-10 w-full items-center justify-center [-webkit-app-region:drag]"
          data-slot="beam-rail-drag-region"
        >
          <button
            aria-label="Beam Home"
            className={cn(
              'group relative flex size-9 cursor-pointer items-center justify-center rounded-[6px]',
              'border border-[rgba(255,176,32,0.35)] bg-[rgba(255,176,32,0.12)] text-(--beam-accent)',
              'transition-[color,background-color,border-color,box-shadow,opacity] duration-(--beam-dur-control) ease-(--beam-ease-enter) [-webkit-app-region:no-drag]',
              'hover:border-(--beam-accent) hover:bg-[rgba(255,176,32,0.22)] hover:shadow-[0_0_12px_rgba(255,176,32,0.25)]'
            )}
            onClick={() => navigate(NEW_CHAT_ROUTE)}
            type="button"
          >
            <span className="font-mono text-[14px] font-bold tracking-tight">B</span>
          </button>
        </div>

        {/* Primary Destination Stack */}
        <nav aria-label="Destinations" className="flex w-full flex-col items-center gap-1.5 px-1.5">
          {RAIL_DESTINATIONS.map(dest => {
            const active = isCurrent(dest)

            return (
              <Tip key={dest.id} label={`${dest.label}${dest.shortcut ? ` (${dest.shortcut})` : ''}`} side="right">
                <button
                  aria-current={active ? 'page' : undefined}
                  aria-label={dest.label}
                  className={cn(
                    'relative flex size-10 items-center justify-center rounded-[6px] text-[15px]',
                    'transition-colors duration-120 [-webkit-app-region:no-drag]',
                    active
                      ? 'bg-[rgba(255,176,32,0.12)] text-(--beam-accent) font-semibold before:absolute before:left-[-6px] before:top-2 before:bottom-2 before:w-[3px] before:rounded-r before:bg-(--beam-accent)'
                      : 'text-(--beam-text-secondary) hover:bg-[rgba(242,237,228,0.06)] hover:text-(--beam-text-primary)'
                  )}
                  onClick={e => {
                    e.stopPropagation()

                    if (dest.action) {
                      dest.action()

                      return
                    }

                    if (active && dest.id !== 'runs') {
                      navigate(NEW_CHAT_ROUTE)

                      return
                    }

                    if (dest.id === 'workspace') {
                      if (e.shiftKey || e.ctrlKey || e.altKey) {
                        const dt = (window as any).beamDesktop

                        if (dt?.openWorkspaceWindow) {
                          dt.openWorkspaceWindow()

                          return
                        }
                      }

                      navigate(dest.route!)

                      return
                    }

                    if (dest.route === '/office') {
                      navigate(NEW_CHAT_ROUTE)
                    } else if (dest.route) {
                      navigate(dest.route)
                    }
                  }}
                  type="button"
                >
                  <Codicon name={dest.icon} />
                </button>
              </Tip>
            )
          })}
        </nav>
      </div>

      {/* Bottom Anchor Stack: Approvals & Control */}
      <div className="flex w-full flex-col items-center gap-2 px-1.5">
        <Tip label="Approvals (0 waiting)" side="right">
          <button
            aria-label="Approvals"
            className={cn(
              'relative flex size-10 items-center justify-center rounded-[6px] text-[15px]',
              'text-(--beam-text-muted) hover:bg-[rgba(242,237,228,0.06)] hover:text-(--beam-text-secondary)',
              'transition-colors duration-120 [-webkit-app-region:no-drag]'
            )}
            type="button"
          >
            <Codicon name="shield" />
          </button>
        </Tip>

        <Tip label="Control (Settings)" side="right">
          <button
            aria-current={pathname.startsWith(SETTINGS_ROUTE) ? 'page' : undefined}
            aria-label="Control"
            className={cn(
              'relative flex size-10 items-center justify-center rounded-[6px] text-[15px]',
              'transition-colors duration-120 [-webkit-app-region:no-drag]',
              pathname.startsWith(SETTINGS_ROUTE)
                ? 'bg-[rgba(255,176,32,0.12)] text-(--beam-accent) font-semibold before:absolute before:left-[-6px] before:top-2 before:bottom-2 before:w-[3px] before:rounded-r before:bg-(--beam-accent)'
                : 'text-(--beam-text-secondary) hover:bg-[rgba(242,237,228,0.06)] hover:text-(--beam-text-primary)'
            )}
            onClick={() => navigate(SETTINGS_ROUTE)}
            type="button"
          >
            <Codicon name="settings-gear" />
          </button>
        </Tip>
      </div>
    </aside>
  )
})
