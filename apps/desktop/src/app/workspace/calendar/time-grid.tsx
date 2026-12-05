import { useStore } from '@nanostores/react'
import { useEffect, useMemo, useRef, useState } from 'react'

import { Codicon } from '@/components/ui/codicon'
import {
  dayKey,
  fmtHour,
  fmtShortDay,
  fmtTime,
  isToday,
  MINUTES_IN_DAY,
  minutesOfDay,
  parseDayKey,
  snapMs,
  startOfWeek
} from '@/lib/calendar/datetime'
import {
  type AllDayInput,
  layoutAllDayEvents,
  layoutDayEvents,
  type LayoutInput
} from '@/lib/calendar/layout'
import {
  type AllDayOccurrence,
  expandAllDay,
  expandTimed
} from '@/lib/calendar/recurrence'
import {
  $activeDate,
  $calendarColors,
  $calendarStore,
  $searchQuery,
  $viewMode,
  $visibleCalendars
} from '@/store/calendar'

import type { CalendarEventData } from '../../../../electron/calendar-types'

interface TimeGridProps {
  onSelectEvent: (event: CalendarEventData, occurrenceStart?: string | number) => void
  onCreateEvent: (start: number, end: number, allDay?: boolean, dayKeyStr?: string) => void
}

const HOUR_HEIGHT = 56 // pixels per hour
const TOTAL_GRID_HEIGHT = 24 * HOUR_HEIGHT

export function TimeGrid({ onSelectEvent, onCreateEvent }: TimeGridProps) {
  const store = useStore($calendarStore)
  const activeDate = useStore($activeDate)
  const viewMode = useStore($viewMode) // 'day' | 'week'
  const visibleCalendars = useStore($visibleCalendars)
  const colors = useStore($calendarColors)
  const searchQuery = useStore($searchQuery).toLowerCase().trim()

  const scrollRef = useRef<HTMLDivElement>(null)
  const [nowMinute, setNowMinute] = useState(() => minutesOfDay(Date.now()))

  // Keep now minute updated every 60s
  useEffect(() => {
    const interval = setInterval(() => {
      setNowMinute(minutesOfDay(Date.now()))
    }, 60000)

    return () => clearInterval(interval)
  }, [])

  // Auto-scroll to 7:30 AM on mount
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = 7.5 * HOUR_HEIGHT
    }
  }, [])

  // Derive visible day columns
  const dayCols: Date[] = []

  if (viewMode === 'day') {
    dayCols.push(new Date(activeDate.getTime()))
  } else {
    const monday = startOfWeek(activeDate, 1)

    for (let i = 0; i < 7; i++) {
      const d = new Date(monday.getTime())
      d.setDate(d.getDate() + i)
      dayCols.push(d)
    }
  }

  const startDayKey = dayKey(dayCols[0])
  const endDayKey = dayKey(dayCols[dayCols.length - 1])

  // Window bounds in epoch-ms UTC
  const winStartMs = parseDayKey(startDayKey).getTime()
  const winEndMs = parseDayKey(endDayKey).getTime() + 86400000

  // Filter events by calendar visibility & search query
  const eligibleEvents = store.events.filter(ev => {
    if (!visibleCalendars.has(ev.calendarId)) {return false}

    if (searchQuery) {
      const match =
        ev.title.toLowerCase().includes(searchQuery) ||
        ev.notes.toLowerCase().includes(searchQuery) ||
        ev.location.toLowerCase().includes(searchQuery)

      if (!match) {return false}
    }

    return true
  })

  // Expand occurrences into window
  const timedOccurrences = expandTimed(eligibleEvents, winStartMs, winEndMs)
  const allDayOccurrences = expandAllDay(eligibleEvents, startDayKey, endDayKey)

  // Layout all-day lane
  const dayKeyToCol = new Map<string, number>(dayCols.map((d, i) => [dayKey(d), i]))
  const allDayInputs: AllDayInput[] = []
  const allDayMap = new Map<string, AllDayOccurrence>()

  allDayOccurrences.forEach((occ, idx) => {
    const id = `allday-${occ.event.id}-${idx}`
    const startCol = dayKeyToCol.get(occ.start) ?? 0
    const endCol = dayKeyToCol.has(occ.end) ? dayKeyToCol.get(occ.end)! : dayCols.length

    if (startCol < dayCols.length && endCol > 0) {
      allDayInputs.push({
        id,
        startCol: Math.max(0, startCol),
        endCol: Math.min(dayCols.length, Math.max(startCol + 1, endCol))
      })
      allDayMap.set(id, occ)
    }
  })

  const placedAllDay = layoutAllDayEvents(allDayInputs)
  const allDayRowCount = placedAllDay.length > 0 ? Math.max(...placedAllDay.map(p => p.row)) + 1 : 0
  const allDayLaneHeight = Math.max(32, allDayRowCount * 24 + 8)

  const tzLabel = useMemo(() => {
    try {
      const parts = new Intl.DateTimeFormat(undefined, { timeZoneName: 'short' }).formatToParts(new Date())

      return parts.find(p => p.type === 'timeZoneName')?.value || 'Local'
    } catch {
      return 'Local'
    }
  }, [])

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden select-none bg-neutral-950">
      {/* Header Row: Days & All-Day Lane */}
      <div className="border-b border-neutral-800 bg-neutral-900/90 flex flex-col z-10 shadow-xs">
        {/* Days Header */}
        <div className="flex">
          {/* Time axis spacer */}
          <div className="w-16 shrink-0 border-r border-neutral-800/80 p-2 text-right text-[10px] text-neutral-500 font-medium">
            {tzLabel}
          </div>

          {/* Day columns headers */}
          <div className="flex-1 grid" style={{ gridTemplateColumns: `repeat(${dayCols.length}, 1fr)` }}>
            {dayCols.map((colDate, idx) => {
              const today = isToday(colDate)

              return (
                <div
                  className={`py-2 px-1 text-center border-r border-neutral-800/60 last:border-r-0 ${
                    today ? 'bg-blue-950/20' : ''
                  }`}
                  key={idx}
                >
                  <div className="text-[11px] font-semibold tracking-wider uppercase text-neutral-400">
                    {fmtShortDay(colDate)}
                  </div>
                  <div
                    className={`inline-flex items-center justify-center w-7 h-7 rounded-full text-sm font-bold mt-0.5 ${
                      today
                        ? 'bg-blue-600 text-white shadow-sm'
                        : 'text-neutral-200'
                    }`}
                  >
                    {colDate.getDate()}
                  </div>
                </div>
              )
            })}
          </div>
        </div>

        {/* All-Day Events Lane (if any or min height) */}
        {allDayOccurrences.length > 0 && (
          <div className="flex border-t border-neutral-800/60 bg-neutral-900/40">
            <div className="w-16 shrink-0 border-r border-neutral-800/80 text-[10px] text-neutral-500 p-2 text-right font-medium">
              all-day
            </div>
            <div
              className="flex-1 relative"
              style={{ height: `${allDayLaneHeight}px` }}
            >
              {placedAllDay.map(placed => {
                const occ = allDayMap.get(placed.id)

                if (!occ) {return null}
                const color = colors.get(occ.event.calendarId) ?? '#1a73e8'
                const leftPct = (placed.startCol / dayCols.length) * 100
                const widthPct = ((placed.endCol - placed.startCol) / dayCols.length) * 100

                return (
                  <button
                    aria-label={`${occ.event.title} (${occ.start} to ${occ.end})`}
                    className="absolute h-5 px-2 rounded text-[11px] font-medium text-white truncate text-left shadow-xs transition-opacity hover:opacity-90"
                    key={placed.id}
                    onClick={() => onSelectEvent(occ.event, occ.overrideOf ?? occ.start)}
                    style={{
                      top: `${placed.row * 24 + 4}px`,
                      left: `calc(${leftPct}% + 2px)`,
                      width: `calc(${widthPct}% - 4px)`,
                      backgroundColor: color
                    }}
                    type="button"
                  >
                    {occ.event.title || '(No title)'}
                  </button>
                )
              })}
            </div>
          </div>
        )}
      </div>

      {/* 24-Hour Scrollable Grid */}
      <div className="flex-1 overflow-y-auto relative flex" ref={scrollRef}>
        {/* Time Labels Column */}
        <div className="w-16 shrink-0 border-r border-neutral-800/80 bg-neutral-950/80 select-none">
          {Array.from({ length: 24 }).map((_, hour) => (
            <div
              className="relative text-right pr-2 text-[11px] text-neutral-500 font-medium"
              key={hour}
              style={{ height: `${HOUR_HEIGHT}px` }}
            >
              <span className="-top-2.5 relative">{fmtHour(hour)}</span>
            </div>
          ))}
        </div>

        {/* Day Columns */}
        <div
          className="flex-1 grid relative"
          style={{
            gridTemplateColumns: `repeat(${dayCols.length}, 1fr)`,
            height: `${TOTAL_GRID_HEIGHT}px`
          }}
        >
          {/* Horizontal Hour Lines (background) */}
          <div className="absolute inset-0 pointer-events-none flex flex-col">
            {Array.from({ length: 24 }).map((_, hour) => (
              <div
                className="border-b border-neutral-800/40 w-full"
                key={hour}
                style={{ height: `${HOUR_HEIGHT}px` }}
              />
            ))}
          </div>

          {/* Each Day Column */}
          {dayCols.map((colDate, colIdx) => {
            const currentDayKey = dayKey(colDate)
            const today = isToday(colDate)
            const colStartMs = parseDayKey(currentDayKey).getTime()
            const colEndMs = colStartMs + 86400000

            // Filter timed occurrences for this day column
            const dayOccurrences = timedOccurrences.filter(
              occ => occ.start < colEndMs && occ.end > colStartMs
            )

            // Convert to LayoutInput in minutes of the day
            const layoutInputs: LayoutInput[] = dayOccurrences.map(occ => {
              const startMin = Math.max(0, Math.floor((occ.start - colStartMs) / 60000))
              const endMin = Math.min(MINUTES_IN_DAY, Math.ceil((occ.end - colStartMs) / 60000))

              return {
                id: `${occ.event.id}-${occ.start}`,
                start: startMin,
                end: Math.max(startMin + 15, endMin) // minimum 15 min height
              }
            })

            const positioned = layoutDayEvents(layoutInputs)
            const occMap = new Map(dayOccurrences.map(occ => [`${occ.event.id}-${occ.start}`, occ]))

            const handleColumnClick = (e: React.MouseEvent<HTMLDivElement>) => {
              const rect = e.currentTarget.getBoundingClientRect()
              const offsetY = e.clientY - rect.top
              const minute = Math.floor((offsetY / TOTAL_GRID_HEIGHT) * MINUTES_IN_DAY)
              const clickedMs = colStartMs + snapMs(minute * 60000, 15)
              onCreateEvent(clickedMs, clickedMs + 3600000, false, currentDayKey)
            }

            return (
              <div
                className={`relative border-r border-neutral-800/60 last:border-r-0 cursor-pointer ${
                  today ? 'bg-blue-950/10' : ''
                }`}
                key={colIdx}
                onClick={handleColumnClick}
              >
                {/* Red "Now" line */}
                {today && (
                  <div
                    className="absolute left-0 right-0 z-20 pointer-events-none flex items-center"
                    style={{ top: `${(nowMinute / MINUTES_IN_DAY) * TOTAL_GRID_HEIGHT}px` }}
                  >
                    <div className="w-2.5 h-2.5 rounded-full bg-red-500 -ml-1.5 shadow-sm" />
                    <div className="flex-1 h-[2px] bg-red-500 shadow-sm" />
                  </div>
                )}

                {/* Render Positioned Events */}
                {positioned.map(pos => {
                  const occ = occMap.get(pos.id)

                  if (!occ) {return null}
                  const color = colors.get(occ.event.calendarId) ?? '#1a73e8'

                  const topPx = (pos.start / MINUTES_IN_DAY) * TOTAL_GRID_HEIGHT
                  const heightPx = Math.max(18, ((pos.end - pos.start) / MINUTES_IN_DAY) * TOTAL_GRID_HEIGHT)
                  const leftPct = pos.left * 100
                  const widthPct = pos.width * 100

                  return (
                    <div
                      className="absolute rounded-lg p-1.5 text-xs text-white overflow-hidden shadow-sm hover:ring-2 hover:ring-white/40 cursor-pointer transition-all flex flex-col justify-between"
                      key={pos.id}
                      onClick={e => {
                        e.stopPropagation()
                        onSelectEvent(occ.event, occ.overrideOf ?? occ.start)
                      }}
                      style={{
                        top: `${topPx}px`,
                        height: `${heightPx}px`,
                        left: `calc(${leftPct}% + 1px)`,
                        width: `calc(${widthPct}% - 2px)`,
                        backgroundColor: color
                      }}
                    >
                      <div className="flex items-start justify-between gap-1">
                        <span className="font-semibold truncate text-[11px] leading-tight">
                          {occ.event.title || '(No title)'}
                        </span>
                        {occ.event.recur && (
                          <Codicon className="text-[10px] opacity-75 shrink-0" name="sync" />
                        )}
                      </div>

                      {heightPx > 36 && (
                        <div className="text-[10px] opacity-85 truncate">
                          {fmtTime(occ.start)}
                          {occ.event.location ? ` • ${occ.event.location}` : ''}
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
