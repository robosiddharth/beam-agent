import { useState } from 'react'

import { BeamStoreRoomPane } from '@/app/files/beam-storeroom-pane'
import { OfficePackPane } from '@/app/office/office-pack-pane'
import { BeamCalendarPane } from '@/app/workspace/beam-calendar-pane'
import { BeamWorkPane } from '@/app/workspace/beam-work-pane'
import { Codicon } from '@/components/ui/codicon'

type WorkspaceAppId = 'hub' | 'work' | 'calendar' | 'sheets' | 'slides' | 'storeroom' | 'write'

interface WorkspaceApp {
  id: Exclude<WorkspaceAppId, 'hub'>
  num: number
  title: string
  subtitle: string
  icon: string
  badge?: string
}

const WORKSPACE_APPS: WorkspaceApp[] = [
  {
    id: 'work',
    num: 4,
    title: 'BEAM Work',
    subtitle: 'Establishes work management (Projects, Tasks & Sprints)',
    icon: 'checklist',
    badge: 'Ready'
  },
  {
    id: 'calendar',
    num: 5,
    title: 'BEAM Calendar',
    subtitle: 'Adds scheduling and reminders',
    icon: 'calendar',
    badge: 'Ready'
  },
  {
    id: 'write',
    num: 6,
    title: 'BEAM Write',
    subtitle: 'Block-based notes & sovereign docs',
    icon: 'book',
    badge: 'Ready'
  },
  {
    id: 'sheets',
    num: 7,
    title: 'BEAM Sheets',
    subtitle: 'Spreadsheet engine & local data modeling',
    icon: 'table',
    badge: 'Ready'
  },
  {
    id: 'slides',
    num: 8,
    title: 'BEAM Slides',
    subtitle: 'Presentation editor & AI slide decks',
    icon: 'presentation',
    badge: 'Ready'
  },
  {
    id: 'storeroom',
    num: 9,
    title: 'BEAM Store room',
    subtitle: 'Sovereign files, relationships & drives',
    icon: 'archive',
    badge: 'Ready'
  }
]

export function WorkspaceHubPane() {
  const [selectedApp, setSelectedApp] = useState<WorkspaceAppId>('hub')

  // Render individual Workspace Sub-Apps
  if (selectedApp !== 'hub') {
    const appMeta = WORKSPACE_APPS.find(a => a.id === selectedApp)

    return (
      <div className="flex h-full w-full flex-col">
        <div className="h-9 px-3 bg-[var(--beam-surface-sidebar,#1d1b18)] border-b border-[var(--beam-border-hairline,rgba(242,237,228,0.08))] flex items-center justify-between">
          <button
            className="flex items-center gap-1.5 text-xs text-(--beam-text-muted) hover:text-(--beam-text-primary) transition-colors"
            onClick={() => setSelectedApp('hub')}
          >
            <Codicon name="arrow-left" size="12px" />
            <span>Back to Workspace Hub</span>
          </button>
          <div className="flex items-center gap-2">
            <Codicon className="text-(--beam-accent)" name={appMeta?.icon || 'briefcase'} size="14px" />
            <span className="text-xs font-semibold text-(--beam-accent)">{appMeta?.title}</span>
          </div>
        </div>
        <div className="flex-1 min-h-0">
          {selectedApp === 'work' && <BeamWorkPane />}
          {selectedApp === 'calendar' && <BeamCalendarPane />}
          {selectedApp === 'write' && <OfficePackPane focusApp="write" />}
          {selectedApp === 'sheets' && <OfficePackPane focusApp="sheets" />}
          {selectedApp === 'slides' && <OfficePackPane focusApp="slides" />}
          {selectedApp === 'storeroom' && <BeamStoreRoomPane />}
        </div>
      </div>
    )
  }

  return (
    <div className="flex h-full w-full flex-col bg-[var(--beam-surface-elevated,#151412)] text-(--beam-text-primary) select-none">
      {/* Workspace Hub Header */}
      <div className="px-6 py-5 border-b border-[var(--beam-border-hairline,rgba(242,237,228,0.08))] bg-[var(--beam-surface-sidebar,#1d1b18)] flex items-center justify-between">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <Codicon className="text-(--beam-accent)" name="briefcase" size="18px" />
            <h1 className="text-base font-bold text-(--beam-text-primary)">BEAM Workspace</h1>
          </div>
          <p className="text-xs text-(--beam-text-muted)">
            Unified suite of sovereign productivity applications connected to your central AI agent.
          </p>
        </div>
        <button
          aria-label="Open in Separate Window"
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-[6px] bg-[rgba(242,237,228,0.06)] hover:bg-[rgba(242,237,228,0.12)] border border-[rgba(242,237,228,0.08)] text-xs font-medium text-(--beam-text-primary) transition-colors"
          onClick={() => {
            const dt = (window as any).beamDesktop

            if (dt?.openWorkspaceWindow) {
              dt.openWorkspaceWindow()
            } else {
              window.open('#/workspace', '_blank', 'width=1280,height=850')
            }
          }}
          type="button"
        >
          <Codicon className="text-(--beam-accent)" name="empty-window" size="14px" />
          <span>Open in Separate Window</span>
        </button>
      </div>

      {/* Grid of Workspace Applications */}
      <div className="flex-1 overflow-y-auto p-6">
        <div className="max-w-4xl mx-auto grid grid-cols-1 md:grid-cols-2 gap-4">
          {WORKSPACE_APPS.map(app => (
            <div
              className="p-4 rounded-[8px] border transition-all duration-150 flex flex-col justify-between cursor-pointer bg-[rgba(242,237,228,0.03)] border-[rgba(242,237,228,0.08)] hover:border-(--beam-accent) hover:bg-[rgba(255,176,32,0.04)] group"
              key={app.id}
              onClick={() => setSelectedApp(app.id)}
            >
              <div>
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2.5">
                    <div className="w-8 h-8 rounded-[6px] bg-[rgba(242,237,228,0.05)] border border-[rgba(242,237,228,0.08)] flex items-center justify-center text-(--beam-text-muted) group-hover:text-(--beam-accent) group-hover:border-(--beam-accent) transition-colors">
                      <Codicon name={app.icon} size="16px" />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[11px] text-(--beam-accent)">#{app.num}</span>
                        <h3 className="text-sm font-semibold text-(--beam-text-primary)">{app.title}</h3>
                      </div>
                      <p className="text-[11px] text-(--beam-text-muted)">{app.subtitle}</p>
                    </div>
                  </div>
                  {app.badge && (
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-[rgba(255,176,32,0.12)] text-(--beam-accent) border border-[rgba(255,176,32,0.2)] font-mono">
                      {app.badge}
                    </span>
                  )}
                </div>
              </div>

              <div className="pt-3 border-t border-[rgba(242,237,228,0.04)] flex items-center justify-between text-xs text-(--beam-text-muted)">
                <span className="group-hover:text-(--beam-text-primary) transition-colors">Launch application</span>
                <Codicon
                  className="group-hover:text-(--beam-accent) group-hover:translate-x-0.5 transition-all"
                  name="arrow-right"
                  size="12px"
                />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
