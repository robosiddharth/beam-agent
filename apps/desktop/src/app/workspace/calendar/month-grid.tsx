import { useStore } from '@nanostores/react'
import { useState } from 'react'

import { Codicon } from '@/components/ui/codicon'
import { addDayKey, dayKey, fmtTime, isToday, parseDayKey, startOfWeek } from '@/lib/calendar/datetime'
import { type AllDayOccurrence, expandAllDay, expandTimed, type TimedOccurrence } from '@/lib/calendar/recurrence'
import { $activeDate, $calendarColors, $calendarStore, $searchQuery, $visibleCalendars } from '@/store/calendar'

import type { CalendarEventData } from '../../../../electron/calendar-types'

interface MonthGridProps {
  onSelectEvent: (event: CalendarEventData, occurrenceStart?: string | number) => void
  onCreateEvent: (start: number, end: number, allDay?: boolean, dayKeyStr?: string) => void
}

export function MonthGrid({ onSelectEvent, onCreateEvent }: MonthGridProps) {
  const store = useStore($calendarStore)
  const activeDate = useStore($activeDate)
  const visibleCalendars = useStore($visibleCalendars)
  const colors = useStore($calendarColors)
  const searchQuery = useStore($searchQuery).toLowerCase().trim()

  const [expandedDayKey, setExpandedDayKey] = useState<string | null>(null)

  const year = activeDate.getFullYear()
  const month = activeDate.getMonth()

  // First day of grid: Monday on or before the 1st of month
  const firstOfMonth = new Date(year, month, 1)
  const firstGridDay = startOfWeek(firstOfMonth, 1)

  // Build 35 or 42 grid cells
  const gridDays: Date[] = []
  const cursor = new Date(firstGridDay.getTime())

  for (let i = 0; i < 35; i++) {
    gridDays.push(new Date(cursor.getTime()))
    cursor.setDate(cursor.getDate() + 1)
  }

  // If month extends past 35 days, push 7 more for a 6th week
  if (gridDays[34].getMonth() === month && gridDays[34].getDate() < 28) {
    for (let i = 0; i < 7; i++) {
      gridDays.push(new Date(cursor.getTime()))
      cursor.setDate(cursor.getDate() + 1)
    }
  }

  const startDayKey = dayKey(gridDays[0])
  const endDayKey = dayKey(gridDays[gridDays.length - 1])

  const winStartMs = parseDayKey(startDayKey).getTime()
  const winEndMs = parseDayKey(endDayKey).getTime() + 86400000

  // Filter events
  const eligibleEvents = store.events.filter(ev => {
    if (!visibleCalendars.has(ev.calendarId)) {
      return false
    }

    if (searchQuery) {
      const match =
        ev.title.toLowerCase().includes(searchQuery) ||
        ev.notes.toLowerCase().includes(searchQuery) ||
        ev.location.toLowerCase().includes(searchQuery)

      if (!match) {
        return false
      }
    }

    return true
  })

  // Expand occurrences into month window
  const timedOccurrences = expandTimed(eligibleEvents, winStartMs, winEndMs)
  const allDayOccurrences = expandAllDay(eligibleEvents, startDayKey, endDayKey)

  // Map occurrences by day key for O(1) lookup in cells
  const dayEventsMap = new Map<string, Array<{ occ: TimedOccurrence | AllDayOccurrence; isAllDay: boolean }>>()

  for (const occ of allDayOccurrences) {
    let cur = occ.start

    while (cur < occ.end && cur <= endDayKey) {
      const list = dayEventsMap.get(cur) ?? []
      list.push({ occ, isAllDay: true })
      dayEventsMap.set(cur, list)
      cur = addDayKey(cur, 1)
    }
  }

  for (const occ of timedOccurrences) {
    const key = dayKey(new Date(occ.start))
    const list = dayEventsMap.get(key) ?? []
    list.push({ occ, isAllDay: false })
    dayEventsMap.set(key, list)
  }

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden select-none bg-neutral-950">
      {/* Weekday column headers */}
      <div className="grid grid-cols-7 border-b border-neutral-800 bg-neutral-900/90 text-center py-2 text-xs font-semibold uppercase tracking-wider text-neutral-400">
        {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(name => (
          <div key={name}>{name}</div>
        ))}
      </div>

      {/* Month Days Matrix */}
      <div className="flex-1 grid grid-cols-7" style={{ gridTemplateRows: `repeat(${gridDays.length / 7}, 1fr)` }}>
        {gridDays.map((cellDate, idx) => {
          const currentDayKey = dayKey(cellDate)
          const inMonth = cellDate.getMonth() === month
          const today = isToday(cellDate)
          const items = dayEventsMap.get(currentDayKey) ?? []

          const maxVisible = 3
          const visibleItems = items.slice(0, maxVisible)
          const overflowCount = items.length - maxVisible

          return (
            <div
              className={`border-b border-r border-neutral-800/60 p-1 flex flex-col justify-between overflow-hidden cursor-pointer transition-colors hover:bg-neutral-900/40 ${
                inMonth ? 'bg-neutral-950' : 'bg-neutral-950/40 text-neutral-600'
              } ${today ? 'bg-blue-950/15' : ''}`}
              key={idx}
              onClick={() => {
                const noonMs = parseDayKey(currentDayKey).getTime() + 12 * 3600000
                onCreateEvent(noonMs, noonMs + 3600000, true, currentDayKey)
              }}
            >
              {/* Day header */}
              <div className="flex items-center justify-between mb-1 px-1">
                <span
                  className={`inline-flex items-center justify-center w-6 h-6 rounded-full text-xs font-bold ${
                    today ? 'bg-blue-600 text-white shadow-sm' : inMonth ? 'text-neutral-200' : 'text-neutral-600'
                  }`}
                >
                  {cellDate.getDate()}
                </span>
                {items.length > 0 && (
                  <span className="text-[10px] text-neutral-500 font-medium">
                    {items.length} {items.length === 1 ? 'event' : 'events'}
                  </span>
                )}
              </div>

              {/* Event chips in day cell */}
              <div className="flex-1 flex flex-col gap-0.5 overflow-hidden">
                {visibleItems.map((item, itemIdx) => {
                  const ev = item.occ.event
                  const color = colors.get(ev.calendarId) ?? '#1a73e8'

                  return (
                    <button
                      aria-label={ev.title}
                      className="w-full text-left px-1.5 py-0.5 rounded text-[11px] font-medium truncate transition-opacity hover:opacity-85 flex items-center gap-1 shadow-xs"
                      key={itemIdx}
                      onClick={e => {
                        e.stopPropagation()
                        onSelectEvent(
                          ev,
                          item.occ.overrideOf ??
                            (item.isAllDay ? (item.occ as AllDayOccurrence).start : (item.occ as TimedOccurrence).start)
                        )
                      }}
                      style={{
                        backgroundColor: item.isAllDay ? color : `${color}25`,
                        color: item.isAllDay ? '#ffffff' : color,
                        borderLeft: item.isAllDay ? undefined : `3px solid ${color}`
                      }}
                      type="button"
                    >
                      {!item.isAllDay && (
                        <span className="text-[9px] opacity-75 font-semibold shrink-0">
                          {fmtTime((item.occ as TimedOccurrence).start)}
                        </span>
                      )}
                      <span className="truncate">{ev.title || '(No title)'}</span>
                      {ev.recur && <Codicon className="text-[9px] opacity-75 shrink-0 ml-auto" name="sync" />}
                    </button>
                  )
                })}

                {overflowCount > 0 && (
                  <button
                    className="text-[10px] font-semibold text-neutral-400 hover:text-blue-400 px-1 py-0.5 text-left transition-colors"
                    onClick={e => {
                      e.stopPropagation()
                      setExpandedDayKey(currentDayKey)
                    }}
                    type="button"
                  >
                    +{overflowCount} more
                  </button>
                )}
              </div>
            </div>
          )
        })}
      </div>

      {/* "+N more" Popover Dialog */}
      {expandedDayKey && (
        <div
          className="fixed inset-0 z-40 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4"
          onClick={() => setExpandedDayKey(null)}
        >
          <div
            className="w-80 bg-neutral-900 border border-neutral-800 rounded-xl p-4 shadow-2xl flex flex-col gap-3 text-neutral-200"
            onClick={e => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-neutral-800 pb-2">
              <span className="font-semibold text-sm">Events for {expandedDayKey}</span>
              <button
                className="p-1 rounded hover:bg-neutral-800 text-neutral-400"
                onClick={() => setExpandedDayKey(null)}
                type="button"
              >
                <Codicon className="text-xs" name="close" />
              </button>
            </div>

            <div className="flex flex-col gap-1 max-h-60 overflow-y-auto">
              {(dayEventsMap.get(expandedDayKey) ?? []).map((item, idx) => {
                const ev = item.occ.event
                const color = colors.get(ev.calendarId) ?? '#1a73e8'

                return (
                  <button
                    className="w-full text-left px-2 py-1.5 rounded-lg text-xs font-medium text-white truncate hover:opacity-85"
                    key={idx}
                    onClick={() => {
                      setExpandedDayKey(null)
                      onSelectEvent(
                        ev,
                        item.occ.overrideOf ??
                          (item.isAllDay ? (item.occ as AllDayOccurrence).start : (item.occ as TimedOccurrence).start)
                      )
                    }}
                    style={{ backgroundColor: color }}
                    type="button"
                  >
                    <div className="flex items-center justify-between">
                      <span className="truncate">{ev.title || '(No title)'}</span>
                      {!item.isAllDay && (
                        <span className="text-[10px] opacity-80 shrink-0 ml-2">
                          {fmtTime((item.occ as TimedOccurrence).start)}
                        </span>
                      )}
                    </div>
                  </button>
                )
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
