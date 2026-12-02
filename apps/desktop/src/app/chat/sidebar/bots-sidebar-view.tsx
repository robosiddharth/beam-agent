import { useStore } from '@nanostores/react'
import { atom } from 'nanostores'
import { lazy, Suspense } from 'react'

import { Codicon } from '@/components/ui/codicon'
import { triggerHaptic } from '@/lib/haptics'

export const $botsSidebarOpen = atom(false)

const BotsPane = lazy(async () => ({ default: (await import('@/plugins/beam-bots/roster-pane')).BotsPane }))

export function useBotsSidebarOpen(): boolean {
  return useStore($botsSidebarOpen)
}

export function SidebarSearchPill({
  value,
  onChange
}: {
  value: string
  onChange: (next: string) => void
}) {
  return (
    <div className="relative mb-2.5 px-0.5">
      <Codicon
        className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-(--beam-text-secondary) opacity-60"
        name="search"
        size="13px"
      />
      <input
        className="h-[32px] w-full rounded-full border border-[rgba(255,255,255,0.08)] bg-[rgba(255,255,255,0.04)] pl-8 pr-3 text-xs text-(--beam-text-primary) transition-all placeholder:text-(--beam-text-secondary)/60 focus:border-[rgba(255,176,32,0.4)] focus:bg-[rgba(255,255,255,0.06)] focus:outline-none"
        onChange={e => onChange(e.target.value)}
        placeholder="Search or enter a command..."
        type="text"
        value={value}
      />
    </div>
  )
}

export function BotsSidebarView({ fallback }: { fallback: React.ReactNode }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 items-center justify-between border-b border-(--beam-border-subtle) px-2 pb-2 pt-1">
        <button
          className="flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium text-(--beam-text-secondary) hover:bg-[rgba(255,255,255,0.06)] hover:text-(--beam-text-primary) [-webkit-app-region:no-drag]"
          onClick={() => {
            triggerHaptic('tap')
            $botsSidebarOpen.set(false)
          }}
          type="button"
        >
          <Codicon name="arrow-left" size="13px" />
          <span>Back</span>
        </button>
        <span className="text-xs font-semibold tracking-wide text-(--beam-text-primary)">Bots</span>
        <span className="w-10" />
      </div>
      <div className="flex min-h-0 flex-1 flex-col pt-1">
        <Suspense fallback={fallback}>
          <BotsPane />
        </Suspense>
      </div>
    </div>
  )
}
