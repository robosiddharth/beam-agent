/**
 * Beam Office Pack pane — the install gate and the app launcher.
 *
 * Not installed: an honest empty state with what the pack is, what it costs
 * on disk, and where it comes from — installing is opt-in, never automatic.
 * Installed: the three editors (Write / Sheets / Slides) with real versions.
 * The pane itself is mounted on the existing /write, /sheets and /slides
 * routes (and the workspace hub), so nothing office-related exists in the UI
 * until this pack is present.
 */

import { useStore } from '@nanostores/react'
import { useState } from 'react'
import { useNavigate } from 'react-router'

import { Codicon } from '@/components/ui/codicon'
import {
  $officePack,
  installOfficePack,
  officePackApps,
  refreshOfficePackStatus,
  uninstallOfficePack
} from '@/store/office-pack'

const DEFAULT_SOURCE_HINT = 'github.com/SIDROBO-AI/BEAM-AI-OFFICE'

const APP_ICONS: Record<string, string> = {
  write: 'notebook',
  sheets: 'table',
  slides: 'screen-full'
}

const APP_KINDS: Record<string, string> = {
  word: 'Word processor',
  spreadsheet: 'Spreadsheet',
  presentation: 'Presentations'
}

function formatMb(bytes: number): string {
  return `${(bytes / 1048576).toFixed(1)} MB`
}

export function OfficePackPane({ focusApp }: { focusApp?: string }) {
  const state = useStore($officePack)
  const [sourceUrl, setSourceUrl] = useState('')
  const navigate = useNavigate()

  if (state.status === 'unknown') {
    return (
      <div className="flex h-full items-center justify-center text-xs text-[var(--beam-text-tertiary,#8a8378)]">
        Checking Office Pack…
      </div>
    )
  }

  if (state.status === 'not-installed') {
    return (
      <div className="flex h-full items-center justify-center overflow-y-auto p-6">
        <div className="w-full max-w-md rounded-lg border border-[rgba(242,237,228,0.08)] bg-[rgba(242,237,228,0.03)] p-6 text-center">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-[rgba(42,100,200,0.15)]">
            <Codicon className="text-[#6ea8ff]" name="book" size="24px" />
          </div>
          <h2 className="mb-1 text-sm font-semibold text-[var(--beam-text-primary,#f2ede4)]">Beam Office Pack</h2>
          <p className="mb-4 text-xs leading-relaxed text-[var(--beam-text-secondary,#a89f92)]">
            Adds Write, Sheets and Slides — full document, spreadsheet and presentation editors that open and
            save real .docx, .xlsx and .pptx files, completely offline. Nothing is bundled with Beam: the pack
            downloads once (~14 MB on disk), and uninstalling removes it entirely.
          </p>

          {state.install.active ? (
            <div className="mb-4">
              <div className="mb-2 flex items-center justify-center gap-2 text-xs text-[var(--beam-text-secondary,#a89f92)]">
                <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-[#6ea8ff] border-t-transparent" />
                {state.install.phase === 'extracting'
                  ? 'Extracting pack…'
                  : state.install.received !== null
                    ? `Downloading… ${formatMb(state.install.received)}${state.install.total ? ` of ${formatMb(state.install.total)}` : ''}`
                    : 'Downloading…'}
              </div>
              {state.install.total !== null && state.install.received !== null && (
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-[rgba(242,237,228,0.08)]">
                  <div
                    className="h-full rounded-full bg-[#2a64c8] transition-all"
                    style={{ width: `${Math.min(100, (state.install.received / state.install.total) * 100)}%` }}
                  />
                </div>
              )}
            </div>
          ) : (
            <>
              {state.install.phase === 'error' && state.install.message && (
                <div className="mb-3 rounded border border-[rgba(220,80,80,0.3)] bg-[rgba(220,80,80,0.08)] p-2 text-xs text-[#e08585]">
                  {state.install.message}
                </div>
              )}
              <button
                className="mb-3 w-full cursor-pointer rounded-md bg-[#2a64c8] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#3572d9]"
                onClick={() => void installOfficePack(sourceUrl.trim() || undefined)}
              >
                Install Office Pack
              </button>
              <details className="text-left">
                <summary className="cursor-pointer text-[10px] text-[var(--beam-text-tertiary,#8a8378)] hover:text-[var(--beam-text-secondary,#a89f92)]">
                  Use a custom pack source
                </summary>
                <input
                  className="mt-2 w-full rounded border border-[rgba(242,237,228,0.12)] bg-[rgba(0,0,0,0.2)] px-2 py-1.5 text-[11px] text-[var(--beam-text-primary,#f2ede4)] outline-none focus:border-[#2a64c8]"
                  onChange={event => setSourceUrl(event.target.value)}
                  placeholder={`Default: ${DEFAULT_SOURCE_HINT}`}
                  value={sourceUrl}
                />
              </details>
            </>
          )}

          <p className="mt-4 text-[10px] leading-relaxed text-[var(--beam-text-tertiary,#8a8378)]">
            Based on VibeOffice (Apache License 2.0). The editors run on your machine and never upload your files.
          </p>
        </div>
      </div>
    )
  }

  // Installed: launcher. A `focusApp` route opens that editor directly.
  if (focusApp) {
    return <OfficeEditorHost app={focusApp} />
  }

  const apps = officePackApps()

  return (
    <div className="flex h-full flex-col items-center justify-center overflow-y-auto p-6">
      <div className="w-full max-w-lg">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-[var(--beam-text-primary,#f2ede4)]">Office</h2>
            <p className="text-[11px] text-[var(--beam-text-secondary,#a89f92)]">
              {state.manifest?.name} v{state.manifest?.version}
              {state.manifest?.basedOn ? ` · ${state.manifest.basedOn}` : ''}
            </p>
          </div>
          <div className="flex gap-2">
            <button
              className="cursor-pointer rounded border border-[rgba(242,237,228,0.12)] px-2 py-1 text-[10px] text-[var(--beam-text-secondary,#a89f92)] hover:bg-[rgba(242,237,228,0.06)]"
              onClick={() => navigate('/settings?tab=office-space')}
            >
              Settings
            </button>
            <button
              className="cursor-pointer rounded border border-[rgba(242,237,228,0.12)] px-2 py-1 text-[10px] text-[var(--beam-text-secondary,#a89f92)] hover:bg-[rgba(242,237,228,0.06)]"
              onClick={() => void refreshOfficePackStatus()}
            >
              Check for updates
            </button>
            <button
              className="cursor-pointer rounded border border-[rgba(220,80,80,0.25)] px-2 py-1 text-[10px] text-[#e08585] hover:bg-[rgba(220,80,80,0.08)]"
              onClick={() => void uninstallOfficePack()}
            >
              Uninstall
            </button>
          </div>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {apps.map(appItem => (
            <button
              className="group cursor-pointer rounded-lg border border-[rgba(242,237,228,0.08)] bg-[rgba(242,237,228,0.03)] p-4 text-left transition-colors hover:border-[rgba(42,100,200,0.4)] hover:bg-[rgba(42,100,200,0.08)]"
              key={appItem.id}
              onClick={() => navigate(`/office/${appItem.id}`)}
            >
              <div className="mb-2 flex h-9 w-9 items-center justify-center rounded-md bg-[rgba(42,100,200,0.15)]">
                <Codicon
                  className="text-[#6ea8ff] group-hover:scale-110"
                  name={APP_ICONS[appItem.id] ?? 'book'}
                  size="18px"
                />
              </div>
              <div className="text-xs font-semibold text-[var(--beam-text-primary,#f2ede4)]">{appItem.name}</div>
              <div className="mt-0.5 text-[10px] text-[var(--beam-text-tertiary,#8a8378)]">
                {APP_KINDS[appItem.kind] ?? appItem.kind}
                {appItem.ext?.length ? ` · .${appItem.ext.slice(0, 3).join(' .')}` : ''}
              </div>
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}

/** The guest webview that hosts an installed editor. Loaded from the local
 *  pack over its dedicated scheme and partition — the guest has no Node, no
 *  popup permission, and downloads land in Beam's files folder via main. */
function OfficeEditorHost({ app }: { app: string }) {
  const state = useStore($officePack)
  const appEntry = officePackApps().find(entry => entry.id === app || entry.page.startsWith(app))

  if (state.status !== 'installed') {
    return (
      <div className="flex h-full items-center justify-center text-xs text-[var(--beam-text-secondary,#a89f92)]">
        Office Pack is not installed.
      </div>
    )
  }

  if (!appEntry) {
    return (
      <div className="flex h-full items-center justify-center text-xs text-[var(--beam-text-secondary,#a89f92)]">
        The installed pack does not include “{app}”.
      </div>
    )
  }

  const basePage = appEntry.page.endsWith('.html')
    ? appEntry.page
    : `${appEntry.page.replace(/\/?$/, '')}/index.html`

  const pagePath = basePage.includes('?') ? `${basePage}&new=1` : `${basePage}?new=1`

  return (
    <div className="flex h-full w-full flex-1 overflow-hidden bg-white">
      <webview
        className="h-full w-full flex-1"
        key={appEntry.id}
        partition="persist:office-pack"
        src={`office-pack://pack/${pagePath}`}
        style={{ display: 'flex', width: '100%', height: '100%', minWidth: '100%', minHeight: '100%', border: 'none' }}
      />
    </div>
  )
}
