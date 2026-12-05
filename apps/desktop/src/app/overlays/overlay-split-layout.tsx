import { Fragment, memo, type ReactNode, useEffect, useId, useState } from 'react'

import { Button } from '@/components/ui/button'
import { DisclosureCaret } from '@/components/ui/disclosure-caret'
import { TabDropdown } from '@/components/ui/tab-dropdown'
import { useI18n } from '@/i18n'
import type { IconComponent } from '@/lib/icons'
import { cn } from '@/lib/utils'

import { PAGE_MAX_W } from '../layout-constants'

import { OVERLAY_TOP_CLEARANCE } from './overlay-view'

// The wide rail and the narrow dropdown swap at exactly the width where
// OverlaySplitLayout drops to a single column, so the rail never stacks.
const RAIL_HIDDEN = 'max-[47.5rem]:hidden'
const BAR_HIDDEN = 'hidden max-[47.5rem]:flex'

interface OverlaySplitLayoutProps {
  children: ReactNode
  className?: string
}

interface OverlaySidebarProps {
  children: ReactNode
  className?: string
}

interface OverlayMainProps {
  children: ReactNode
  className?: string
}

interface OverlayNavItemProps {
  active: boolean
  current?: boolean
  icon: IconComponent
  /** Stable identity for the row, used as its `data-tour` handle. */
  id?: string
  label: string
  // Renders as an indented child of another nav item: smaller icon and a
  // lighter active state so it never competes with the boxed parent item.
  nested?: boolean
  onClick: () => void
  trailing?: ReactNode
}

export function OverlaySplitLayout({ children, className }: OverlaySplitLayoutProps) {
  return (
    <div
      className={cn(
        // Narrow: one column, and pin rows to [nav-bar auto | main 1fr] — without
        // an explicit template the grid's default align-content:stretch splits the
        // height evenly across the two rows, shoving the content to mid-screen.
        'grid h-full min-h-0 flex-1 grid-cols-[13rem_minmax(0,1fr)] overflow-hidden bg-transparent max-[47.5rem]:grid-cols-1 max-[47.5rem]:grid-rows-[auto_minmax(0,1fr)]',
        className
      )}
    >
      {children}
    </div>
  )
}

export function OverlaySidebar({ children, className }: OverlaySidebarProps) {
  return (
    <aside
      className={cn(
        // The left links sit beside (not under) the floating close button, so
        // they ride up via the shorter shared OVERLAY_TOP_CLEARANCE (same line
        // as a Panel header) instead of main's taller X-clearance. The bg still
        // fills from the card's top edge, so there's no gap above the sidebar.
        'flex min-h-0 flex-col gap-0.5 overflow-y-auto bg-(--ui-sidebar-surface-background) px-2.5 pb-3',
        OVERLAY_TOP_CLEARANCE,
        className
      )}
      // Every overlay's left nav (settings, cron, profiles, agents) answers to
      // one name, so a tour can point at "the nav" without knowing which
      // overlay is open. See lib/tour.
      data-tour="overlay-nav"
    >
      {children}
    </aside>
  )
}

export function OverlayMain({ children, className }: OverlayMainProps) {
  return (
    <main
      className={cn(
        // Main sits UNDER the floating close button (top-right), so it keeps the
        // taller top pad to clear the X — unlike the sidebar / Panel header,
        // which sit to its left and ride up via OVERLAY_TOP_CLEARANCE. All four
        // paddings are 1/3 tighter than the raw values (×2/3): the wide/narrow
        // top clearance, the bottom gutter, and the horizontal clamp gutter
        // (inlined from PAGE_INSET_X so only overlay panes tighten, not the
        // shared page gutter). Narrow top drops toward the OverlayNav bar.
        'mx-auto flex min-h-0 w-full flex-1 flex-col overflow-hidden bg-transparent pb-2 pt-[calc((var(--titlebar-height)/2+1rem)*2/3)] max-[47.5rem]:pt-[calc(0.5rem*2/3)] px-[clamp(0.8333rem,2.6667vw,2.6667rem)]',
        PAGE_MAX_W,
        className
      )}
    >
      {children}
    </main>
  )
}

// Selected-row treatment. The Beam accent carries the selection; the elevated
// surface and hairline arrive as translucent mixes because those two Beam
// constants are authored for dark and would otherwise paint a dark chip on a
// light sidebar. Accent-tinted translucency reads the same in both modes.
const SELECTED_ROW_CLASS =
  'border-[color-mix(in_srgb,var(--beam-accent)_45%,var(--beam-border-hairline))] bg-[color-mix(in_srgb,var(--beam-surface-elevated)_10%,color-mix(in_srgb,var(--beam-accent)_12%,transparent))] font-medium text-foreground'
// Ancestor of the current page (a plugin whose sub-page is open, or a category
// above the active view): named, not filled, so exactly one row reads as
// selected.
const ANCESTOR_ROW_CLASS =
  'border-transparent bg-transparent font-medium text-foreground hover:bg-(--chrome-action-hover)'

export const OverlayNavItem = memo(function OverlayNavItem({
  active,
  current = active,
  icon: Icon,
  id,
  label,
  nested,
  onClick,
  trailing
}: OverlayNavItemProps) {
  return (
    <button
      aria-current={current ? 'page' : undefined}
      className={cn(
        'flex h-7 w-full items-center justify-start gap-2 rounded-md border px-2 text-left text-[length:var(--conversation-text-font-size)] font-normal transition-colors',
        nested
          ? active
            ? current
              ? 'border-transparent bg-[color-mix(in_srgb,var(--beam-accent)_12%,transparent)] font-medium text-foreground'
              : ANCESTOR_ROW_CLASS
            : 'border-transparent bg-transparent text-(--ui-text-tertiary) hover:bg-(--chrome-action-hover) hover:text-foreground'
          : active
            ? current
              ? SELECTED_ROW_CLASS
              : ANCESTOR_ROW_CLASS
            : 'border-transparent bg-transparent text-(--ui-text-secondary) hover:bg-(--chrome-action-hover) hover:text-foreground'
      )}
      // Names the row by its own id, so a tour can address one link
      // (`[data-tour="nav-models"]`) instead of guessing at nth-child.
      data-tour={id ? `nav-${id}` : undefined}
      onClick={onClick}
      type="button"
    >
      <Icon
        className={cn(
          'shrink-0',
          nested ? 'size-3.5' : 'size-4',
          active && current ? 'text-(--beam-accent)' : active ? 'text-foreground/70' : 'text-muted-foreground/80'
        )}
      />
      <span className="min-w-0 flex-1 truncate">{label}</span>
      {trailing}
    </button>
  )
})

export interface OverlayNavLink {
  active: boolean
  icon: IconComponent
  id: string
  label: string
  onSelect: () => void
  /** Third level (a group child's own sub-pages, e.g. Settings ▸ Plugins ▸
   *  <plugin> ▸ <sub-page>): listed under the child while it is active. */
  children?: OverlayNavLink[]
}

export interface OverlayNavGroup extends OverlayNavLink {
  /** Sub-links: revealed by navigation or independently by the disclosure.
   *  Always listed (flattened + indented) in the narrow dropdown. */
  children?: OverlayNavLink[]
  /** Visual break before this group — a spacer on the rail, a separator in
   *  the dropdown. */
  gapBefore?: boolean
  /** Starts a named section: a small heading on the rail (a separator in the
   *  dropdown). Categories in Settings use this so every view stays one level
   *  deep and keeps its own sub-pages. */
  section?: string
}

// Data-driven pane nav: one model renders a persistent left rail on wide
// viewports and a single dropdown bar on narrow ones (matching the tab
// dropdown in PageSearchShell), so every OverlaySplitLayout pane degrades the
// same way instead of stacking its whole sidebar. Drop it in as the first
// child of an OverlaySplitLayout, before OverlayMain.
export function OverlayNav({ footer, groups }: { footer?: ReactNode; groups: OverlayNavGroup[] }) {
  const { t } = useI18n()
  const navId = useId()
  const [disclosures, setDisclosures] = useState<Record<string, boolean>>({})
  const activeGroup = groups.find(group => group.active)
  const activeGroupId = activeGroup?.id
  const activeChildId = activeGroup?.children?.find(child => child.active)?.id

  // Route entry reveals its branch. Explicitly opened inactive branches stay
  // open, while automatically revealed branches fold when leaving them.
  useEffect(() => {
    if (!activeGroupId) {
      return
    }

    setDisclosures(previous => {
      if (previous[activeGroupId] !== false) {
        return previous
      }

      const next = { ...previous }
      delete next[activeGroupId]

      return next
    })
  }, [activeGroupId, activeChildId])

  return (
    <>
      <OverlaySidebar className={RAIL_HIDDEN}>
        {/* Brand header matching Beam settings specification */}
        <div className="mb-3 px-1 pt-1">
          <div className="flex items-center gap-2 mb-3">
            <div className="flex size-5 items-center justify-center rounded bg-emerald-700 text-white font-bold text-xs">
              B
            </div>
            <span className="text-[13px] font-semibold text-foreground tracking-tight">Beam settings</span>
          </div>
          <div className="flex h-8 w-full items-center justify-between rounded-md border border-neutral-200 dark:border-neutral-800 bg-background/50 px-2 text-xs text-muted-foreground shadow-xs">
            <span className="truncate">Search settings</span>
            <kbd className="pointer-events-none rounded border border-neutral-300 dark:border-neutral-700 bg-muted/60 px-1 py-0.5 text-[10px] font-mono text-muted-foreground">Ctrl K</kbd>
          </div>
        </div>

        {groups.map(group => {
          const hasChildren = Boolean(group.children?.length)
          const expanded = disclosures[group.id] ?? group.active
          const childrenId = `${navId}-${group.id}`

          return (
            <Fragment key={group.id}>
              {group.section && (
                <div
                  className="px-2 pb-1 pt-3 text-[0.6875rem] font-medium uppercase tracking-[0.08em] text-(--ui-text-tertiary) first:pt-0"
                  role="presentation"
                >
                  {group.section}
                </div>
              )}
              {group.gapBefore && <div aria-hidden className="h-2" />}
              <div className="relative">
                <OverlayNavItem
                  active={group.active}
                  current={group.active && !group.children?.some(child => child.active)}
                  icon={group.icon}
                  id={group.id}
                  label={group.label}
                  onClick={() => {
                    if (hasChildren) {
                      setDisclosures(previous => {
                        if (previous[group.id] !== false) {
                          return { ...previous, [group.id]: false }
                        }
                        return { ...previous, [group.id]: true }
                      })
                    }
                    group.onSelect()
                  }}
                  trailing={
                    hasChildren ? (
                      <span className="size-5 shrink-0" />
                    ) : group.id === 'config:model' ? (
                      <span className="size-1.5 rounded-full bg-amber-500 shrink-0" />
                    ) : null
                  }
                />
                {hasChildren && (
                  <button
                    aria-controls={childrenId}
                    aria-expanded={expanded}
                    aria-label={`${expanded ? 'Collapse' : 'Expand'}: ${group.label}`}
                    className="absolute right-1 top-1 flex size-5 items-center justify-center rounded text-(--ui-text-tertiary) hover:bg-(--chrome-action-hover) hover:text-foreground"
                    onClick={() =>
                      setDisclosures(previous => ({
                        ...previous,
                        [group.id]: !(previous[group.id] ?? group.active)
                      }))
                    }
                    type="button"
                  >
                    <DisclosureCaret open={expanded} />
                  </button>
                )}
              </div>
              {hasChildren && expanded && (
                <div className="flex flex-col gap-0.5 pl-4" id={childrenId}>
                  {group.children!.map(child => (
                    <Fragment key={child.id}>
                      <OverlayNavItem
                        active={child.active}
                        current={child.active && !child.children?.some(sub => sub.active)}
                        icon={child.icon}
                        id={child.id}
                        label={child.label}
                        nested
                        onClick={child.onSelect}
                      />
                      {child.active && child.children && child.children.length > 0 && (
                        <div className="flex flex-col gap-0.5 pl-4">
                          {child.children.map(sub => (
                            <OverlayNavItem
                              key={sub.id}
                              active={sub.active}
                              current={sub.active}
                              icon={sub.icon}
                              id={sub.id}
                              label={sub.label}
                              nested
                              onClick={sub.onSelect}
                            />
                          ))}
                        </div>
                      )}
                    </Fragment>
                  ))}
                </div>
              )}
            </Fragment>
          )
        })}
        {footer && <div className="mt-auto flex items-center gap-1 pt-2">{footer}</div>}
      </OverlaySidebar>

      {/* Narrow: ride the OverlayView titlebar strip so the dropdown shares the
          close button's row instead of taking its own. The bar is
          pointer-events-none (children opt back in) so the floating X underneath
          stays clickable; pr clears it, no-drag beats the strip's drag region,
          and the height matches the strip so the trigger lines up with the X. */}
      <div
        className={cn(
          'pointer-events-none relative z-20 h-[calc(var(--titlebar-height)+0.1875rem)] items-center justify-between gap-2 pl-3 pr-[calc(var(--titlebar-tools-right,0.75rem)+2.25rem)]',
          BAR_HIDDEN
        )}
      >
        <div className="pointer-events-auto min-w-0 [-webkit-app-region:no-drag]">
          <TabDropdown
            align="start"
            items={groups.flatMap(group => [
              {
                active: group.active && !group.children?.some(child => child.active),
                icon: group.icon,
                id: group.id,
                label: group.label,
                onSelect: group.onSelect,
                separatorBefore: group.gapBefore || Boolean(group.section)
              },
              ...(group.children ?? []).flatMap(child => [
                {
                  active: child.active && !child.children?.some(grandchild => grandchild.active),
                  icon: child.icon,
                  id: child.id,
                  indent: true,
                  label: child.label,
                  onSelect: child.onSelect
                },
                ...(child.children ?? []).map(grandchild => ({
                  active: grandchild.active,
                  icon: grandchild.icon,
                  id: grandchild.id,
                  indent: true,
                  label: `${child.label} › ${grandchild.label}`,
                  onSelect: grandchild.onSelect
                }))
              ])
            ])}
          />
        </div>
        {footer && (
          <div className="pointer-events-auto flex shrink-0 items-center gap-1 [-webkit-app-region:no-drag]">
            {footer}
          </div>
        )}
      </div>
    </>
  )
}
