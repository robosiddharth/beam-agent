import { useStore } from '@nanostores/react'
import { useEffect, useState } from 'react'

import { Codicon } from '@/components/ui/codicon'
import { addDayKey, dayKey, parseDayKey, snapMs } from '@/lib/calendar/datetime'
import {
  $calendarStore,
  createEvent,
  deleteEvent,
  deleteRecurringOccurrence,
  editRecurringOccurrence,
  updateEvent
} from '@/store/calendar'

import type { CalendarEventData, RecurRule } from '../../../../electron/calendar-types'

export interface EventEditorProps {
  initial?: Partial<CalendarEventData> & { occurrenceStart?: string | number }
  isOpen: boolean
  onClose: () => void
}

export function EventEditorDialog({ initial, isOpen, onClose }: EventEditorProps) {
  const store = useStore($calendarStore)

  const isExisting = Boolean(initial?.id)
  const isOccurrence = Boolean(initial?.occurrenceStart && initial?.recur)

  const defaultStart = initial?.start ?? snapMs(Date.now() + 3600000)

  const defaultEnd =
    initial?.end ?? (typeof defaultStart === 'number' ? defaultStart + 3600000 : addDayKey(defaultStart, 1))

  const [title, setTitle] = useState(initial?.title ?? '')
  const [calendarId, setCalendarId] = useState(initial?.calendarId ?? store.calendars[0]?.id ?? 'personal')
  const [allDay, setAllDay] = useState(initial?.allDay ?? false)

  // Start & End state
  const [startDateStr, setStartDateStr] = useState<string>(() =>
    typeof defaultStart === 'string' ? defaultStart : dayKey(new Date(defaultStart))
  )

  const [endDateStr, setEndDateStr] = useState<string>(() =>
    typeof defaultEnd === 'string' ? defaultEnd : dayKey(new Date(defaultEnd))
  )

  const [startTimeStr, setStartTimeStr] = useState<string>(() => {
    if (typeof defaultStart === 'number') {
      const d = new Date(defaultStart)

      return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
    }

    return '09:00'
  })

  const [endTimeStr, setEndTimeStr] = useState<string>(() => {
    if (typeof defaultEnd === 'number') {
      const d = new Date(defaultEnd)

      return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
    }

    return '10:00'
  })

  // Recurrence
  const [recurFreq, setRecurFreq] = useState<string>(initial?.recur?.freq ?? 'none')
  const [recurInterval, setRecurInterval] = useState<number>(initial?.recur?.interval ?? 1)

  const [location, setLocation] = useState(initial?.location ?? '')
  const [notes, setNotes] = useState(initial?.notes ?? '')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!isOpen) {
      return
    }

    const nextStart = initial?.start ?? snapMs(Date.now() + 3600000)

    const nextEnd = initial?.end ?? (typeof nextStart === 'number' ? nextStart + 3600000 : addDayKey(nextStart, 1))

    setTitle(initial?.title ?? '')
    setCalendarId(initial?.calendarId ?? store.calendars[0]?.id ?? 'personal')
    setAllDay(initial?.allDay ?? false)
    setStartDateStr(typeof nextStart === 'string' ? nextStart : dayKey(new Date(nextStart)))
    setEndDateStr(typeof nextEnd === 'string' ? nextEnd : dayKey(new Date(nextEnd)))

    if (typeof nextStart === 'number') {
      const d = new Date(nextStart)
      setStartTimeStr(`${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`)
    } else {
      setStartTimeStr('09:00')
    }

    if (typeof nextEnd === 'number') {
      const d = new Date(nextEnd)
      setEndTimeStr(`${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`)
    } else {
      setEndTimeStr('10:00')
    }

    setRecurFreq(initial?.recur?.freq ?? 'none')
    setRecurInterval(initial?.recur?.interval ?? 1)
    setLocation(initial?.location ?? '')
    setNotes(initial?.notes ?? '')
    setError(null)
    setSubmitting(false)
  }, [initial, isOpen, store.calendars])

  if (!isOpen) {
    return null
  }

  const buildTimedInstants = (): { start: number; end: number } => {
    const [sh, sm] = startTimeStr.split(':').map(Number)
    const [eh, em] = endTimeStr.split(':').map(Number)

    const sDate = parseDayKey(startDateStr)
    sDate.setHours(sh, sm, 0, 0)

    const eDate = parseDayKey(endDateStr)
    eDate.setHours(eh, em, 0, 0)

    let start = sDate.getTime()
    let end = eDate.getTime()

    if (end <= start) {
      end = start + 1800000
    } // enforce 30m minimum

    return { start, end }
  }

  const buildRecurRule = (): RecurRule | null => {
    if (recurFreq === 'none') {
      return null
    }

    return {
      freq: recurFreq as RecurRule['freq'],
      interval: Math.max(1, recurInterval),
      byDay: [],
      count: 0,
      until: null
    }
  }

  const handleSave = async (scope: 'all' | 'single' = 'all') => {
    if (submitting) {
      return
    }
    setSubmitting(true)
    setError(null)
    const finalTitle = title.trim() || '(No title)'

    try {
      if (allDay) {
        let endDay = endDateStr

        if (endDay <= startDateStr) {
          endDay = addDayKey(startDateStr, 1)
        }

        const payload = {
          calendarId,
          title: finalTitle,
          notes,
          location,
          allDay: true,
          start: startDateStr,
          end: endDay,
          recur: buildRecurRule(),
          exdates: initial?.exdates ?? []
        }

        if (isExisting) {
          if (scope === 'single' && initial?.occurrenceStart && initial.id) {
            await editRecurringOccurrence(initial.id, initial.occurrenceStart, payload)
          } else {
            await updateEvent({ ...payload, id: initial!.id! })
          }
        } else {
          await createEvent(payload)
        }
      } else {
        const { start, end } = buildTimedInstants()

        const payload = {
          calendarId,
          title: finalTitle,
          notes,
          location,
          allDay: false,
          start,
          end,
          recur: buildRecurRule(),
          exdates: initial?.exdates ?? []
        }

        if (isExisting) {
          if (scope === 'single' && initial?.occurrenceStart && initial.id) {
            await editRecurringOccurrence(initial.id, initial.occurrenceStart, payload)
          } else {
            await updateEvent({ ...payload, id: initial!.id! })
          }
        } else {
          await createEvent(payload)
        }
      }

      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save event')
    } finally {
      setSubmitting(false)
    }
  }

  const handleDelete = async (scope: 'all' | 'single' = 'all') => {
    if (!initial?.id || submitting) {
      return
    }
    setSubmitting(true)
    setError(null)

    try {
      if (scope === 'single' && initial.occurrenceStart) {
        await deleteRecurringOccurrence(initial.id, initial.occurrenceStart)
      } else {
        await deleteEvent(initial.id)
      }

      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete event')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
      <div className="w-full max-w-lg bg-neutral-900 border border-neutral-800 rounded-2xl shadow-2xl overflow-hidden flex flex-col text-neutral-200 animate-in fade-in zoom-in-95 duration-150">
        {/* Header */}
        <div className="px-5 py-4 border-b border-neutral-800 flex items-center justify-between">
          <h3 className="text-base font-semibold text-neutral-100">{isExisting ? 'Edit event' : 'New event'}</h3>
          <button
            className="p-1 rounded-lg hover:bg-neutral-800 text-neutral-400 hover:text-neutral-200 transition-colors"
            onClick={onClose}
            type="button"
          >
            <Codicon className="text-base" name="close" />
          </button>
        </div>

        {/* Form Body */}
        <div className="p-5 flex flex-col gap-4 overflow-y-auto max-h-[75vh]">
          {/* Title */}
          <div>
            <input
              autoFocus
              className="w-full px-3 py-2 text-base font-medium bg-neutral-800/80 border border-neutral-700/80 rounded-xl text-neutral-100 placeholder-neutral-500 focus:outline-none focus:border-blue-500"
              onChange={e => setTitle(e.target.value)}
              placeholder="Add title"
              type="text"
              value={title}
            />
          </div>

          {/* Calendar Picker & All Day Toggle */}
          <div className="flex items-center justify-between gap-4">
            <div className="flex items-center gap-2 flex-1">
              <span className="text-xs text-neutral-400">Calendar:</span>
              <select
                className="bg-neutral-800 border border-neutral-700 text-xs rounded-lg px-2.5 py-1.5 text-neutral-200 focus:outline-none focus:border-blue-500"
                onChange={e => setCalendarId(e.target.value)}
                value={calendarId}
              >
                {store.calendars.map(cal => (
                  <option key={cal.id} value={cal.id}>
                    {cal.name}
                  </option>
                ))}
              </select>
            </div>

            <label className="flex items-center gap-2 text-xs text-neutral-300 cursor-pointer">
              <input
                checked={allDay}
                className="rounded bg-neutral-800 border-neutral-700 text-blue-600 focus:ring-0"
                onChange={e => setAllDay(e.target.checked)}
                type="checkbox"
              />
              <span>All day</span>
            </label>
          </div>

          {/* Date & Time Picker */}
          <div className="flex flex-col gap-2 p-3 bg-neutral-800/50 rounded-xl border border-neutral-800">
            <div className="flex items-center gap-2">
              <span className="text-xs text-neutral-400 w-12">Start:</span>
              <input
                className="bg-neutral-900 border border-neutral-700 text-xs rounded-lg px-2 py-1 text-neutral-200"
                onChange={e => setStartDateStr(e.target.value)}
                type="date"
                value={startDateStr}
              />
              {!allDay && (
                <input
                  className="bg-neutral-900 border border-neutral-700 text-xs rounded-lg px-2 py-1 text-neutral-200"
                  onChange={e => setStartTimeStr(e.target.value)}
                  type="time"
                  value={startTimeStr}
                />
              )}
            </div>

            <div className="flex items-center gap-2">
              <span className="text-xs text-neutral-400 w-12">End:</span>
              <input
                className="bg-neutral-900 border border-neutral-700 text-xs rounded-lg px-2 py-1 text-neutral-200"
                onChange={e => setEndDateStr(e.target.value)}
                type="date"
                value={endDateStr}
              />
              {!allDay && (
                <input
                  className="bg-neutral-900 border border-neutral-700 text-xs rounded-lg px-2 py-1 text-neutral-200"
                  onChange={e => setEndTimeStr(e.target.value)}
                  type="time"
                  value={endTimeStr}
                />
              )}
            </div>
          </div>

          {/* Recurrence */}
          <div className="flex items-center gap-3">
            <span className="text-xs text-neutral-400 w-14">Repeat:</span>
            <select
              className="bg-neutral-800 border border-neutral-700 text-xs rounded-lg px-2.5 py-1.5 text-neutral-200 focus:outline-none focus:border-blue-500"
              onChange={e => setRecurFreq(e.target.value)}
              value={recurFreq}
            >
              <option value="none">Does not repeat</option>
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
              <option value="yearly">Yearly</option>
            </select>

            {recurFreq !== 'none' && (
              <div className="flex items-center gap-1.5 text-xs text-neutral-400">
                <span>Every</span>
                <input
                  className="w-12 bg-neutral-900 border border-neutral-700 text-xs rounded px-1.5 py-0.5 text-center text-neutral-200"
                  max="99"
                  min="1"
                  onChange={e => setRecurInterval(parseInt(e.target.value) || 1)}
                  type="number"
                  value={recurInterval}
                />
                <span>
                  {recurFreq === 'daily'
                    ? 'day(s)'
                    : recurFreq === 'weekly'
                      ? 'week(s)'
                      : recurFreq === 'monthly'
                        ? 'month(s)'
                        : 'year(s)'}
                </span>
              </div>
            )}
          </div>

          {/* Location */}
          <div className="flex items-center gap-3">
            <span className="text-xs text-neutral-400 w-14">Location:</span>
            <input
              className="flex-1 px-3 py-1.5 text-xs bg-neutral-800/80 border border-neutral-700/80 rounded-lg text-neutral-200 placeholder-neutral-500 focus:outline-none focus:border-blue-500"
              onChange={e => setLocation(e.target.value)}
              placeholder="Add location or call link"
              type="text"
              value={location}
            />
          </div>

          {/* Notes */}
          <div className="flex flex-col gap-1.5">
            <span className="text-xs text-neutral-400">Description / Notes:</span>
            <textarea
              className="w-full px-3 py-2 text-xs bg-neutral-800/80 border border-neutral-700/80 rounded-lg text-neutral-200 placeholder-neutral-500 focus:outline-none focus:border-blue-500 resize-none"
              onChange={e => setNotes(e.target.value)}
              placeholder="Add notes or agenda..."
              rows={3}
              value={notes}
            />
          </div>

          {error && (
            <div
              className="rounded-lg border border-red-800/50 bg-red-950/40 px-3 py-2 text-xs text-red-300"
              role="alert"
            >
              {error}
            </div>
          )}
        </div>

        {/* Footer Actions */}
        <div className="px-5 py-4 border-t border-neutral-800 flex items-center justify-between bg-neutral-900/90">
          <div>
            {isExisting && (
              <div className="flex items-center gap-2">
                {isOccurrence ? (
                  <>
                    <button
                      className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-red-400 hover:bg-red-950/40 border border-red-800/40 transition-colors disabled:opacity-50"
                      disabled={submitting}
                      onClick={() => void handleDelete('single')}
                      type="button"
                    >
                      Delete this event
                    </button>
                    <button
                      className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-red-400 hover:bg-red-950/40 border border-red-800/40 transition-colors disabled:opacity-50"
                      disabled={submitting}
                      onClick={() => void handleDelete('all')}
                      type="button"
                    >
                      Delete all events
                    </button>
                  </>
                ) : (
                  <button
                    className="px-3 py-1.5 rounded-lg text-xs font-medium text-red-400 hover:bg-red-950/40 border border-red-800/40 transition-colors disabled:opacity-50"
                    disabled={submitting}
                    onClick={() => void handleDelete('all')}
                    type="button"
                  >
                    Delete
                  </button>
                )}
              </div>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              className="px-4 py-2 rounded-xl text-xs font-medium text-neutral-300 hover:bg-neutral-800 transition-colors disabled:opacity-50"
              disabled={submitting}
              onClick={onClose}
              type="button"
            >
              Cancel
            </button>

            {isOccurrence ? (
              <>
                <button
                  className="px-3.5 py-2 rounded-xl bg-blue-600/80 hover:bg-blue-600 text-white text-xs font-semibold shadow-sm transition-colors disabled:opacity-50"
                  disabled={submitting}
                  onClick={() => void handleSave('single')}
                  type="button"
                >
                  Save this event
                </button>
                <button
                  className="px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-sm transition-colors disabled:opacity-50"
                  disabled={submitting}
                  onClick={() => void handleSave('all')}
                  type="button"
                >
                  Save all events
                </button>
              </>
            ) : (
              <button
                className="px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-sm transition-colors disabled:opacity-50"
                disabled={submitting}
                onClick={() => void handleSave('all')}
                type="button"
              >
                {submitting ? 'Saving...' : 'Save'}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
