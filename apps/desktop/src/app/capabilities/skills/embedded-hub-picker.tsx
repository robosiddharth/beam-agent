import { useStore } from '@nanostores/react'
import { memo, type PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from 'react'

import { beamApi, type ProfileScope } from '@/beam'
import { Button } from '@/components/ui/button'
import { useI18n } from '@/i18n'
import { openExternalLink } from '@/lib/external-link'
import { ExternalLink, Loader2, Search } from '@/lib/icons'
import { useStoreSelector } from '@/lib/use-session-slice'
import { cn } from '@/lib/utils'
import {
  $hubActions,
  installHubSkill,
  notifyHubActionFailed,
  UPDATE_ALL_KEY,
  updateHubSkills
} from '@/store/hub-actions'
import { notify, notifyError } from '@/store/notifications'
import { $paneHeightOverride, setPaneHeightOverride } from '@/store/panes'

const HUB_ORIGIN = 'https://hermes-agent.nousresearch.com'
const HUB_PICKER_URL = `${HUB_ORIGIN}/marketplace?kind=skills&embed=picker`

const HUB_PANE_ID = 'capabilities-hub'
const HUB_DEFAULT_PX = 380
const HUB_MIN_PX = 120
const HUB_MAX_VH = 0.75
const HUB_COLLAPSED_PX = 4
const HUB_LIST_RESERVED_PX = 176

interface SkillPickMessage {
  identifier?: string
  installCmd?: string
  name?: string
  source?: string
  type?: string
}

interface ClawHubSkillItem {
  slug: string
  displayName?: string
  summary?: string
  ownerHandle?: string
  latestVersion?: { version?: string }
  stats?: { downloads?: number; stars?: number; installs?: number }
}

function ClawHubBrowser({
  installedNames,
  profile
}: {
  installedNames: ReadonlySet<string>
  profile?: ProfileScope
}) {
  const [search, setSearch] = useState('')
  const [skills, setSkills] = useState<ClawHubSkillItem[]>([])
  const [loading, setLoading] = useState(false)
  const [installingSlug, setInstallingSlug] = useState<string | null>(null)

  useEffect(() => {
    let active = true

    const timer = setTimeout(async () => {
      setLoading(true)

      try {
        const query = search.trim()

        const url = query
          ? `https://clawhub.ai/api/v1/search?q=${encodeURIComponent(query)}`
          : 'https://clawhub.ai/api/v1/skills?limit=30'

        const res = await fetch(url)

        if (!res.ok) {throw new Error(`HTTP ${res.status}`)}
        const json = await res.json()

        if (!active) {return}

        if (query && json.results && Array.isArray(json.results)) {
          setSkills(
            json.results.map((r: any) => ({
              slug: r.slug || r.displayName,
              displayName: r.displayName || r.slug,
              summary: r.summary,
              ownerHandle: r.ownerHandle || r.owner?.handle,
              latestVersion: { version: r.version || r.tags?.latest },
              stats: { downloads: r.downloads, stars: r.stars, installs: r.installs }
            }))
          )
        } else if (json.items && Array.isArray(json.items)) {
          setSkills(json.items)
        }
      } catch (err) {
        if (active) {setSkills([])}
      } finally {
        if (active) {setLoading(false)}
      }
    }, 250)

    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [search])

  const handleInstall = async (item: ClawHubSkillItem) => {
    const slug = item.slug
    const label = `openclaw/${slug}`
    setInstallingSlug(slug)
    notify({ kind: 'success', title: `Installing ${label}...`, message: 'Staging to ~/.beam/skills/openclaw/' })

    try {
      await installHubSkill(slug, profile, 'openclaw')
      notify({ kind: 'success', title: `Installed ${label}`, message: 'Skill registered as /openclaw/' + slug })
    } catch (err: any) {
      notifyError(err, `Failed to install ${label}`)
    } finally {
      setInstallingSlug(null)
    }
  }

  return (
    <div className="flex h-full flex-col gap-2 p-2">
      <div className="relative shrink-0">
        <Search className="absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-(--ui-text-tertiary)" />
        <input
          className="w-full rounded-md border border-(--ui-stroke-secondary) bg-(--ui-bg-secondary) py-1.5 pl-8 pr-3 text-xs text-(--ui-text-primary) placeholder:text-(--ui-text-quaternary) focus:border-(--ui-stroke-primary) focus:outline-none"
          onChange={e => setSearch(e.target.value)}
          placeholder="Search OpenClaw skills (ClawHub)..."
          type="text"
          value={search}
        />
        {loading && <Loader2 className="absolute right-2.5 top-1/2 size-3.5 -translate-y-1/2 animate-spin text-(--ui-text-tertiary)" />}
      </div>
      <div className="flex-1 overflow-y-auto pr-1">
        <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
          {skills.map(item => {
            const isInstalled =
              installedNames.has(item.slug) ||
              installedNames.has(`openclaw/${item.slug}`) ||
              installedNames.has(`openclaw:${item.slug}`)

            const isBusy = installingSlug === item.slug

            return (
              <div
                className="flex flex-col justify-between rounded-lg border border-(--ui-stroke-secondary) bg-(--ui-bg-secondary)/60 p-3 hover:border-(--ui-stroke-primary)/50"
                key={item.slug}
              >
                <div>
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-mono text-xs font-semibold text-(--ui-text-primary)">
                      {item.displayName || item.slug}
                    </span>
                    <span className="rounded bg-sky-500/10 px-1.5 py-0.5 text-[0.6rem] font-medium text-sky-400">
                      openclaw
                    </span>
                  </div>
                  {item.ownerHandle && (
                    <p className="text-[0.65rem] text-(--ui-text-quaternary)">by @{item.ownerHandle}</p>
                  )}
                  {item.summary && (
                    <p className="mt-1 line-clamp-2 text-[0.7rem] text-(--ui-text-secondary)">
                      {item.summary}
                    </p>
                  )}
                </div>
                <div className="mt-3 flex items-center justify-between pt-2 border-t border-(--ui-stroke-secondary)/40">
                  <span className="text-[0.6rem] text-(--ui-text-quaternary)">
                    {item.latestVersion?.version ? `v${item.latestVersion.version}` : ''}
                    {item.stats?.downloads ? ` · ${item.stats.downloads} downloads` : ''}
                  </span>
                  <Button
                    disabled={isInstalled || isBusy}
                    onClick={() => handleInstall(item)}
                    size="xs"
                    variant={isInstalled ? 'outline' : 'default'}
                  >
                    {isBusy ? <Loader2 className="size-3 animate-spin" /> : isInstalled ? 'Installed' : '+ Add to Agent'}
                  </Button>
                </div>
              </div>
            )
          })}
          {!loading && skills.length === 0 && (
            <div className="col-span-full py-8 text-center text-xs text-(--ui-text-quaternary)">
              No OpenClaw skills found matching &ldquo;{search}&rdquo;.
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

interface EmbeddedHubPickerProps {
  hidden?: boolean
  installedNames: ReadonlySet<string>
  profile?: ProfileScope
}

export const EmbeddedHubPicker = memo(function EmbeddedHubPicker({
  hidden = false,
  installedNames,
  profile
}: EmbeddedHubPickerProps) {
  const { t } = useI18n()
  const h = t.skills.hub
  const updating = useStoreSelector($hubActions, actions => actions[UPDATE_ALL_KEY]?.running ?? false)
  const heightOverride = useStore($paneHeightOverride(HUB_PANE_ID))
  const height = heightOverride ?? HUB_DEFAULT_PX
  const open = height > HUB_COLLAPSED_PX
  const [dragging, setDragging] = useState(false)
  const [hubSource, setHubSource] = useState<'beam' | 'openclaw'>('openclaw')
  const sectionRef = useRef<HTMLElement>(null)

  const startDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) {
      return
    }

    event.preventDefault()
    const startY = event.clientY
    const startHeight = height
    const column = sectionRef.current?.parentElement
    const columnMax = column ? column.clientHeight - HUB_LIST_RESERVED_PX : Number.POSITIVE_INFINITY
    const max = Math.max(HUB_MIN_PX, Math.round(Math.min(window.innerHeight * HUB_MAX_VH, columnMax)))
    setDragging(true)

    const onMove = (move: globalThis.PointerEvent) => {
      setPaneHeightOverride(
        HUB_PANE_ID,
        Math.round(Math.min(max, Math.max(HUB_MIN_PX, startHeight + (startY - move.clientY))))
      )
    }

    const onUp = () => {
      window.removeEventListener('pointermove', onMove)
      setDragging(false)
    }

    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp, { once: true })
  }

  useEffect(() => {
    if (!open || hubSource !== 'beam') {
      return undefined
    }

    const onMessage = (event: MessageEvent) => {
      if (event.origin !== HUB_ORIGIN) {
        return
      }

      const data = event.data as SkillPickMessage | null

      if (!data || (data.type !== 'beam-skill-pick' && data.type !== 'hermes-skill-pick') || !data.name) {
        return
      }

      const target = String(data.identifier || data.name)
      const label = `beam/${String(data.name)}`

      if (installedNames.has(label) || installedNames.has(target) || installedNames.has(String(data.name))) {
        notify({ kind: 'success', title: h.alreadyInstalled(label), message: '' })

        return
      }

      notify({ kind: 'success', title: h.installStarted(label), message: h.actionLog })
      void installHubSkill(target, profile, 'beam').catch(err => notifyHubActionFailed(err, h.actionFailed, label, profile))
    }

    window.addEventListener('message', onMessage)

    return () => window.removeEventListener('message', onMessage)
  }, [h, installedNames, open, profile, hubSource])

  const updateAll = () => {
    notify({ kind: 'success', title: h.updateStarted, message: h.actionLog })
    void updateHubSkills(profile).catch(err => notifyError(err, h.actionFailed))
  }

  return (
    <section
      className={cn(
        'relative flex min-h-9 flex-col overflow-hidden border-t border-(--ui-stroke-secondary)',
        hidden && 'hidden'
      )}
      ref={sectionRef}
    >
      {/* Top-edge drag sash */}
      <div
        className="group/hubsash absolute inset-x-0 top-0 z-10 h-1 -translate-y-1/2 cursor-row-resize"
        onDoubleClick={() => setPaneHeightOverride(HUB_PANE_ID, undefined)}
        onPointerDown={startDrag}
      >
        <div
          className={cn(
            'absolute inset-x-0 top-1/2 h-px -translate-y-1/2 transition-colors',
            dragging ? 'bg-(--ui-stroke-secondary)' : 'group-hover/hubsash:bg-(--ui-stroke-secondary)'
          )}
        />
      </div>
      <div className="flex shrink-0 items-center justify-between px-3 py-1.5">
        <div className="flex items-center gap-2">
          <span className="text-[0.7rem] font-medium text-(--ui-text-tertiary)">Skills Marketplace</span>
          {open && (
            <div className="flex items-center rounded-md border border-(--ui-stroke-secondary) bg-(--ui-bg-secondary) p-0.5">
              <button
                className={cn(
                  'rounded px-2 py-0.5 text-[0.65rem] font-medium transition-colors',
                  hubSource === 'beam'
                    ? 'bg-(--ui-bg-active) text-(--ui-text-primary) shadow-xs'
                    : 'text-(--ui-text-tertiary) hover:text-(--ui-text-secondary)'
                )}
                onClick={() => setHubSource('beam')}
                type="button"
              >
                Beam Hub
              </button>
              <button
                className={cn(
                  'rounded px-2 py-0.5 text-[0.65rem] font-medium transition-colors',
                  hubSource === 'openclaw'
                    ? 'bg-(--ui-bg-active) text-(--ui-text-primary) shadow-xs'
                    : 'text-(--ui-text-tertiary) hover:text-(--ui-text-secondary)'
                )}
                onClick={() => setHubSource('openclaw')}
                type="button"
              >
                OpenClaw (ClawHub)
              </button>
            </div>
          )}
        </div>
        <div className="flex items-center gap-1">
          <Button
            onClick={() => {
              const profileName = typeof profile === 'string' ? profile : profile?.profile || ''
              const suffix = profileName ? `?profile=${encodeURIComponent(profileName)}` : ''
              void beamApi<{ updates: { name: string }[] }>({ path: `/api/skills/hub/updates${suffix}` })
                .then(res => {
                  const count = res.updates?.length ?? 0
                  notify({
                    kind: 'info',
                    message: count ? `${count} skill update(s) available` : 'All hub skills are up to date'
                  })
                })
                .catch(err => notifyError(err, 'Failed to check skill updates'))
            }}
            size="xs"
            variant="text"
          >
            Check updates
          </Button>
          <Button disabled={updating} onClick={updateAll} size="xs" variant="text">
            {updating && <Loader2 className="size-3 animate-spin" />}
            {updating ? h.updating : h.updateAll}
          </Button>
          <Button onClick={() => setPaneHeightOverride(HUB_PANE_ID, open ? 0 : undefined)} size="xs" variant="text">
            {open ? h.pickerHide : h.pickerBrowse}
          </Button>
        </div>
      </div>
      {open && (
        <div className="flex min-h-0 flex-col gap-1 px-3 pb-2">
          <div
            style={{
              border: '1px solid var(--ui-stroke-secondary)',
              borderRadius: 8,
              flex: `0 1 ${height}px`,
              maxWidth: '100%',
              minHeight: 0,
              minWidth: 320,
              overflow: 'hidden',
              position: 'relative',
              width: '100%'
            }}
          >
            {hubSource === 'beam' ? (
              <div className="flex h-full flex-col items-center justify-center p-6 text-center">
                <div className="max-w-md space-y-2">
                  <p className="text-sm font-semibold text-(--ui-text-primary)">Beam Skills Hub</p>
                  <p className="text-xs text-(--ui-text-secondary) leading-relaxed">
                    Browse community skills directly using OpenClaw (ClawHub) or open the online Beam Marketplace in your browser.
                  </p>
                  <div className="pt-2 flex items-center justify-center gap-2">
                    <Button
                      onClick={() => openExternalLink(`${HUB_ORIGIN}/marketplace?kind=skills`)}
                      size="sm"
                      variant="outline"
                    >
                      <ExternalLink className="mr-1.5 size-3.5" />
                      Open Marketplace
                    </Button>
                    <Button onClick={() => setHubSource('openclaw')} size="sm" variant="default">
                      Browse OpenClaw (ClawHub)
                    </Button>
                  </div>
                </div>
              </div>
            ) : (
              <ClawHubBrowser installedNames={installedNames} profile={profile} />
            )}
          </div>
          <p className="shrink-0 px-1 text-[0.65rem] leading-4 text-(--ui-text-quaternary)">
            {hubSource === 'beam'
              ? 'Browse Beam skills. Skills are saved as /beam/<name>.'
              : 'Browse OpenClaw (ClawHub) community skills. Skills are saved as /openclaw/<name>.'}
          </p>
        </div>
      )}
    </section>
  )
})
