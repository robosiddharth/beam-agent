// Beam Calendar's local store — the whole calendar model lives in one
// user-editable JSON file in userData (local-first: no cloud, no sqlite, no
// sync in v1). Electron is authoritative for the file (machine-scoped fact);
// the renderer reads and edits through the typed bridge, and recurrence
// semantics are the renderer's pure libs (src/lib/calendar), not in here.
//
// Time model: timed events store epoch-ms UTC instants and are rendered in the
// viewer's local zone (floating time, honest v1); all-day events store
// 'YYYY-MM-DD' strings with an EXCLUSIVE end. Overrides (single-instance edits
// of a recurring master) carry masterId + overrideOf and have recur === null.

import fsp from 'node:fs/promises'
import path from 'node:path'

import { app, dialog, ipcMain } from 'electron'

import { parseIcs, writeIcs } from './calendar-ics'

export type { CalendarDef, CalendarEventData, CalendarStoreData, RecurRule } from './calendar-types'
export { DEFAULT_CALENDAR_COLORS } from './calendar-types'
import { DEFAULT_CALENDAR_COLORS } from './calendar-types'
import type { CalendarDef, CalendarEventData, CalendarStoreData, RecurRule } from './calendar-types'

export function calendarStorePath(): string {
  return path.join(app.getPath('userData'), 'calendar-store.json')
}

function defaultCalendars(): CalendarDef[] {
  return [
    { id: 'personal', name: 'Personal', color: '#1a73e8', visible: true },
    { id: 'work', name: 'Work', color: '#33b679', visible: true },
    { id: 'imported', name: 'Imported', color: '#8e24aa', visible: true }
  ]
}

/** Keep only known fields with plausible values; the file is user-editable
 *  JSON in userData — never trust it. Bad events are dropped, not repaired. */
export function sanitizeCalendarStore(raw: unknown): CalendarStoreData {
  const data = (typeof raw === 'object' && raw !== null ? raw : {}) as Record<string, unknown>

  const calendars: CalendarDef[] = Array.isArray(data.calendars)
    ? data.calendars.flatMap(item => {
        const cal = (typeof item === 'object' && item !== null ? item : {}) as Record<string, unknown>

        if (typeof cal.id !== 'string' || !cal.id || typeof cal.name !== 'string') {
          return []
        }

        return [
          {
            id: cal.id.slice(0, 64),
            name: cal.name.slice(0, 80) || 'Untitled',
            color:
              typeof cal.color === 'string' && /^#[0-9a-f]{6}$/i.test(cal.color)
                ? cal.color
                : DEFAULT_CALENDAR_COLORS[0],
            visible: cal.visible !== false
          }
        ]
      })
    : // An absent or corrupt calendars key refills the defaults; an explicit
      // empty array stays empty (the user deleted every calendar).
      defaultCalendars()

  const events: CalendarEventData[] = Array.isArray(data.events)
    ? data.events.flatMap(item => {
        const ev = sanitizeEvent(item)

        return ev ? [ev] : []
      })
    : []

  // An event pointing at a deleted calendar still renders (its color resolves
  // to the first default), so no repair pass here — deletion is honest.
  return { events, calendars }
}

/** Returns null for anything unrenderable (missing id/start, or an end that
 *  starts before it begins). */
export function sanitizeEvent(raw: unknown): CalendarEventData | null {
  const ev = (typeof raw === 'object' && raw !== null ? raw : {}) as Record<string, unknown>

  if (typeof ev.id !== 'string' || !ev.id) {
    return null
  }

  const recurRaw = (typeof ev.recur === 'object' && ev.recur !== null ? ev.recur : null) as Record<
    string,
    unknown
  > | null
  let recur: RecurRule | null = null

  if (recurRaw) {
    const freq = typeof recurRaw.freq === 'string' ? recurRaw.freq : ''

    if (['daily', 'weekly', 'monthly', 'yearly'].includes(freq)) {
      recur = {
        freq: freq as RecurRule['freq'],
        interval:
          typeof recurRaw.interval === 'number' && recurRaw.interval >= 1
            ? Math.min(999, Math.floor(recurRaw.interval))
            : 1,
        byDay: Array.isArray(recurRaw.byDay)
          ? recurRaw.byDay
              .filter((d): d is number => typeof d === 'number' && Number.isInteger(d) && d >= 0 && d <= 6)
              .slice(0, 7)
          : [],
        count: typeof recurRaw.count === 'number' && recurRaw.count >= 0 ? Math.floor(recurRaw.count) : 0,
        until: typeof recurRaw.until === 'number' && recurRaw.until > 0 ? recurRaw.until : null
      }
    }
  }

  const allDay = ev.allDay === true
  const start = allDay ? sanitizeDay(ev.start) : sanitizeMs(ev.start)

  if (start === null) {
    return null
  }

  let end = allDay ? sanitizeDay(ev.end) : sanitizeMs(ev.end)

  if (end === null) {
    // A timed event without a readable end keeps its length; an all-day event
    // is one day by definition (exclusive end = start + 1).
    if (allDay) {
      end = addDaysDay(start as string)
    } else {
      end = (start as number) + 1800000
    }
  }

  if ((allDay && end <= start) || (!allDay && (end as number) <= (start as number))) {
    return null
  }

  const exdates = Array.isArray(ev.exdates)
    ? ev.exdates
        .flatMap(ex => {
          const v = allDay ? sanitizeDay(ex) : sanitizeMs(ex)

          return v === null ? [] : [v]
        })
        .slice(0, 2000)
    : []

  const id = ev.id.slice(0, 128)

  const out: CalendarEventData = {
    id,
    calendarId: typeof ev.calendarId === 'string' && ev.calendarId ? ev.calendarId.slice(0, 64) : 'personal',
    title: typeof ev.title === 'string' ? ev.title.slice(0, 300) : '',
    notes: typeof ev.notes === 'string' ? ev.notes.slice(0, 8000) : '',
    location: typeof ev.location === 'string' ? ev.location.slice(0, 300) : '',
    allDay,
    start,
    end,
    recur,
    exdates
  }

  if (typeof ev.masterId === 'string' && ev.masterId) {
    out.masterId = ev.masterId.slice(0, 128)
  }

  if (ev.overrideOf !== undefined) {
    const overrideOf = allDay ? sanitizeDay(ev.overrideOf) : sanitizeMs(ev.overrideOf)

    if (overrideOf !== null) {
      out.overrideOf = overrideOf
    }
  }

  return out
}

function sanitizeDay(value: unknown): string | null {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : null
}

function sanitizeMs(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function addDaysDay(day: string): string {
  const [y, m, d] = day.split('-').map(Number)
  const next = new Date(Date.UTC(y, m - 1, d + 1))

  return `${next.getUTCFullYear()}-${String(next.getUTCMonth() + 1).padStart(2, '0')}-${String(next.getUTCDate()).padStart(2, '0')}`
}

export async function readCalendarStore(): Promise<CalendarStoreData> {
  try {
    return sanitizeCalendarStore(JSON.parse(await fsp.readFile(calendarStorePath(), 'utf8')))
  } catch {
    return { events: [], calendars: defaultCalendars() }
  }
}

/** Atomic write (temp + rename) so a crash mid-write never truncates the store. */
export async function writeCalendarStore(data: CalendarStoreData): Promise<void> {
  const file = calendarStorePath()
  await fsp.mkdir(path.dirname(file), { recursive: true })
  const tmp = `${file}.tmp`
  await fsp.writeFile(tmp, JSON.stringify(data, null, 2), 'utf8')
  await fsp.rename(tmp, file)
}

let mutationQueue: Promise<unknown> = Promise.resolve()

export async function mutateCalendarStore(
  mutate: (data: CalendarStoreData) => CalendarStoreData | Promise<CalendarStoreData>
): Promise<CalendarStoreData> {
  const run = async () => {
    const current = await readCalendarStore()
    const next = await mutate(current)
    await writeCalendarStore(next)

    return next
  }

  const nextPromise = mutationQueue.then(run, run)
  mutationQueue = nextPromise

  return nextPromise
}

export function registerCalendarIpc(): void {
  ipcMain.handle('beam:calendar:getAll', (): Promise<CalendarStoreData> => readCalendarStore())

  ipcMain.handle('beam:calendar:create', (_event, raw: unknown): Promise<CalendarStoreData> =>
    mutateCalendarStore(data => {
      const ev = sanitizeEvent({ ...(typeof raw === 'object' && raw !== null ? raw : {}), id: newId() })

      return ev ? { ...data, events: [...data.events, ev] } : data
    })
  )

  // An update replaces the stored event wholesale by id (create-or-update, so
  // overrides the renderer split out arrive with their existing id intact).
  ipcMain.handle('beam:calendar:update', (_event, raw: unknown): Promise<CalendarStoreData> =>
    mutateCalendarStore(data => {
      if (typeof raw !== 'object' || raw === null) {
        return data
      }
      const incoming = sanitizeEvent(raw)

      if (!incoming) {
        return data
      }

      return {
        ...data,
        events: [...data.events.filter(ev => ev.id !== incoming.id), incoming]
      }
    })
  )

  // Deleting an override also removes it; deleting a master leaves the orphan
  // overrides visible as plain events (renderer decides when to cascade).
  ipcMain.handle('beam:calendar:delete', (_event, id: unknown): Promise<CalendarStoreData> =>
    mutateCalendarStore(data =>
      typeof id === 'string' ? { ...data, events: data.events.filter(ev => ev.id !== id) } : data
    )
  )

  ipcMain.handle('beam:calendar:setCalendars', (_event, raw: unknown): Promise<CalendarStoreData> =>
    mutateCalendarStore(data => {
      const sanitized = sanitizeCalendarStore({ calendars: raw, events: data.events })

      return { ...data, calendars: sanitized.calendars }
    })
  )

  // Export: save-dialog first, then write only if the user picked a path.
  ipcMain.handle('beam:calendar:exportIcs', async (): Promise<{ ok: boolean; path: string | null }> => {
    const result = await dialog.showSaveDialog({
      title: 'Export calendar',
      defaultPath: path.join(app.getPath('documents'), 'beam-calendar.ics'),
      filters: [{ name: 'iCalendar', extensions: ['ics'] }]
    })

    if (result.canceled || !result.filePath) {
      return { ok: false, path: null }
    }

    const store = await readCalendarStore()
    await fsp.writeFile(result.filePath, writeIcs(store.events, store.calendars), 'utf8')

    return { ok: true, path: result.filePath }
  })

  // Import: file-dialog, parse, merge (existing ids are not re-imported), and
  // make sure the 'imported' calendar exists to hold them.
  ipcMain.handle(
    'beam:calendar:importIcs',
    async (): Promise<{ imported: number; skipped: number; path: string | null }> => {
      const result = await dialog.showOpenDialog({
        title: 'Import calendar',
        defaultPath: app.getPath('documents'),
        filters: [{ name: 'iCalendar', extensions: ['ics'] }],
        properties: ['openFile']
      })

      if (result.canceled || result.filePaths.length === 0) {
        return { imported: 0, skipped: 0, path: null }
      }

      const file = result.filePaths[0]
      let parsed

      try {
        parsed = parseIcs(await fsp.readFile(file, 'utf8'))
      } catch {
        return { imported: 0, skipped: 0, path: file }
      }

      let importedCount = 0

      await mutateCalendarStore(data => {
        const existing = new Set(data.events.map(ev => ev.id))
        const fresh = parsed.events.filter(ev => !existing.has(ev.id))
        importedCount = fresh.length

        const calendars =
          fresh.length > 0 && !data.calendars.some(cal => cal.id === 'imported')
            ? [...data.calendars, { id: 'imported', name: 'Imported', color: '#8e24aa', visible: true }]
            : data.calendars

        return { ...data, events: [...data.events, ...fresh], calendars }
      })

      return { imported: importedCount, skipped: parsed.skipped, path: file }
    }
  )
}

function newId(): string {
  return `evt-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}
