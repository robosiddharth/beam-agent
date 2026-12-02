import { useStore } from '@nanostores/react'

import { Codicon } from '@/components/ui/codicon'
import {
  fmtDayHeading,
  fmtMonthLabel,
  MONTH_NAMES,
  startOfWeek
} from '@/lib/calendar/datetime'
import {
  $activeDate,
  $searchQuery,
  $viewMode,
  type CalendarViewMode,
  jumpToday,
  navigateNext,
  navigatePrev
} from '@/store/calendar'

interface CalendarHeaderProps {
  onOpenCreate: () => void
}

export function CalendarHeader({ onOpenCreate }: CalendarHeaderProps) {
  const activeDate = useStore($activeDate)
  const viewMode = useStore($viewMode)
  const searchQuery = useStore($searchQuery)

  const getHeading = (): string => {
    if (viewMode === 'day') {
      return `${fmtDayHeading(activeDate)}, ${activeDate.getFullYear()}`
    }

    if (viewMode === 'week') {
      const mon = startOfWeek(activeDate, 1)
      const sun = new Date(mon.getTime())
      sun.setDate(sun.getDate() + 6)

      if (mon.getMonth() === sun.getMonth()) {
        return `${MONTH_NAMES[mon.getMonth()]} ${mon.getFullYear()}`
      }

      return `${MONTH_NAMES[mon.getMonth()].slice(0, 3)} – ${MONTH_NAMES[sun.getMonth()].slice(0, 3)} ${sun.getFullYear()}`
    }

    return fmtMonthLabel(activeDate)
  }

  return (
    <header className="h-14 border-b border-neutral-800 px-4 flex items-center justify-between bg-neutral-900/90 select-none">
      {/* Navigation & Title */}
      <div className="flex items-center gap-3">
        <button
          className="px-3 py-1.5 rounded-lg border border-neutral-700 hover:bg-neutral-800 text-xs font-medium text-neutral-200 transition-colors"
          onClick={jumpToday}
          title="Jump to today (shortcut: T)"
          type="button"
        >
          Today
        </button>

        <div className="flex items-center gap-0.5">
          <button
            aria-label="Previous"
            className="p-1.5 rounded-lg hover:bg-neutral-800 text-neutral-400 hover:text-neutral-200 transition-colors"
            onClick={navigatePrev}
            title="Previous (shortcut: J)"
            type="button"
          >
            <Codicon className="text-sm" name="chevron-left" />
          </button>
          <button
            aria-label="Next"
            className="p-1.5 rounded-lg hover:bg-neutral-800 text-neutral-400 hover:text-neutral-200 transition-colors"
            onClick={navigateNext}
            title="Next (shortcut: K)"
            type="button"
          >
            <Codicon className="text-sm" name="chevron-right" />
          </button>
        </div>

        <h2 className="text-base font-semibold text-neutral-100 tracking-tight ml-2">
          {getHeading()}
        </h2>
      </div>

      {/* Search & View Switcher */}
      <div className="flex items-center gap-3">
        {/* Search */}
        <div className="relative w-48">
          <Codicon
            className="absolute left-2.5 top-1/2 -translate-y-1/2 text-neutral-500 text-xs"
            name="search"
          />
          <input
            className="w-full pl-8 pr-3 py-1 text-xs bg-neutral-800/80 border border-neutral-700/80 rounded-lg text-neutral-200 placeholder-neutral-500 focus:outline-none focus:border-blue-500"
            onChange={e => $searchQuery.set(e.target.value)}
            placeholder="Search events..."
            type="text"
            value={searchQuery}
          />
          {searchQuery && (
            <button
              className="absolute right-2 top-1/2 -translate-y-1/2 text-neutral-500 hover:text-neutral-300"
              onClick={() => $searchQuery.set('')}
              type="button"
            >
              <Codicon className="text-xs" name="close" />
            </button>
          )}
        </div>

        {/* View Switcher: Day | Week | Month */}
        <div className="flex items-center p-0.5 bg-neutral-800/80 rounded-lg border border-neutral-700/80 text-xs font-medium">
          {(['day', 'week', 'month'] as CalendarViewMode[]).map(mode => (
            <button
              className={`px-3 py-1 rounded-md transition-all ${
                viewMode === mode
                  ? 'bg-blue-600 text-white font-semibold shadow-sm'
                  : 'text-neutral-400 hover:text-neutral-200'
              }`}
              key={mode}
              onClick={() => $viewMode.set(mode)}
              type="button"
            >
              <span className="capitalize">{mode}</span>
              <span className="ml-1 opacity-50 text-[10px] uppercase">{mode[0]}</span>
            </button>
          ))}
        </div>
      </div>
    </header>
  )
}
