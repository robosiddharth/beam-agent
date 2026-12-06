import { useStore } from '@nanostores/react'
import { useEffect, useState } from 'react'

import { Codicon } from '@/components/ui/codicon'
import { dayKey, isToday, MONTH_NAMES, startOfWeek } from '@/lib/calendar/datetime'
import { $activeDate } from '@/store/calendar'

export function MiniCalendar() {
  const activeDate = useStore($activeDate)
  const [viewDate, setViewDate] = useState(() => new Date(activeDate.getTime()))

  useEffect(() => {
    setViewDate(new Date(activeDate.getTime()))
  }, [activeDate])

  const year = viewDate.getFullYear()
  const month = viewDate.getMonth()

  const firstOfMonth = new Date(year, month, 1)
  const firstGridDay = startOfWeek(firstOfMonth, 0) // Sunday start for mini calendar

  // Build 6 weeks of 7 days
  const days: Date[] = []
  const cursor = new Date(firstGridDay.getTime())

  for (let i = 0; i < 42; i++) {
    days.push(new Date(cursor.getTime()))
    cursor.setDate(cursor.getDate() + 1)
  }

  const prevMonth = () => {
    setViewDate(new Date(year, month - 1, 1))
  }

  const nextMonth = () => {
    setViewDate(new Date(year, month + 1, 1))
  }

  const activeKey = dayKey(activeDate)

  return (
    <div className="select-none px-2 py-3 text-xs">
      <div className="flex items-center justify-between px-1 mb-2">
        <span className="font-semibold text-neutral-200">
          {MONTH_NAMES[month]} {year}
        </span>
        <div className="flex items-center gap-0.5">
          <button
            aria-label="Previous month"
            className="p-1 rounded hover:bg-neutral-800 text-neutral-400 hover:text-neutral-200 transition-colors"
            onClick={prevMonth}
            type="button"
          >
            <Codicon className="text-xs" name="chevron-left" />
          </button>
          <button
            aria-label="Next month"
            className="p-1 rounded hover:bg-neutral-800 text-neutral-400 hover:text-neutral-200 transition-colors"
            onClick={nextMonth}
            type="button"
          >
            <Codicon className="text-xs" name="chevron-right" />
          </button>
        </div>
      </div>

      <div className="grid grid-cols-7 text-center font-medium text-neutral-500 mb-1">
        {['S', 'M', 'T', 'W', 'T', 'F', 'S'].map((d, i) => (
          <span className="h-6 flex items-center justify-center" key={i}>
            {d}
          </span>
        ))}
      </div>

      <div className="grid grid-cols-7 gap-y-0.5 text-center">
        {days.map((date, i) => {
          const key = dayKey(date)
          const inMonth = date.getMonth() === month
          const today = isToday(date)
          const isSelected = key === activeKey

          return (
            <button
              className={`h-6 w-6 mx-auto flex items-center justify-center rounded-full text-[11px] transition-colors ${
                isSelected
                  ? 'bg-blue-600 font-bold text-white shadow-sm'
                  : today
                    ? 'bg-blue-500/20 text-blue-400 font-bold'
                    : inMonth
                      ? 'text-neutral-200 hover:bg-neutral-800'
                      : 'text-neutral-600 hover:bg-neutral-800/50'
              }`}
              key={i}
              onClick={() => {
                $activeDate.set(new Date(date.getTime()))
                setViewDate(new Date(date.getTime()))
              }}
              type="button"
            >
              {date.getDate()}
            </button>
          )
        })}
      </div>
    </div>
  )
}
