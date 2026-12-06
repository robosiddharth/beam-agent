/**
 * Beam Calendar store — renderer mirror of Electron-owned calendar store.
 *
 * Electron is authoritative for calendar-store.json (per state-by-authority);
 * this store holds the loaded cache, view state (active date, mode, selection),
 * and handles the recurrence split-edit logic before handing off to the bridge.
 */

import { atom, computed, onMount } from 'nanostores'

import type { CalendarEventData, CalendarStoreData } from '@/types/calendar'

export type CalendarViewMode = 'day' | 'week' | 'month'

export const $calendarStore = atom<CalendarStoreData>({ events: [], calendars: [] })
export const $calendarLoading = atom<boolean>(true)
export const $activeDate = atom<Date>(new Date())
export const $viewMode = atom<CalendarViewMode>('week')
export const $selectedEventId = atom<string | null>(null)
export const $searchQuery = atom<string>('')

// Filtered events: only visible calendars + optional title/notes query
export const $visibleCalendars = computed(
  $calendarStore,
  store => new Set(store.calendars.filter(cal => cal.visible).map(cal => cal.id))
)

export const $calendarColors = computed(
  $calendarStore,
  store => new Map(store.calendars.map(cal => [cal.id, cal.color]))
)

export function getCalendarBridge() {
  return window.beamDesktop?.calendar ?? null
}

export async function refreshCalendar(): Promise<void> {
  const bridge = getCalendarBridge()

  if (!bridge) {
    $calendarLoading.set(false)

    return
  }

  try {
    const data = await bridge.getAll()
    $calendarStore.set(data)
  } finally {
    $calendarLoading.set(false)
  }
}

export async function createEvent(event: Omit<CalendarEventData, 'id'>): Promise<void> {
  const bridge = getCalendarBridge()

  if (!bridge) {
    return
  }
  const data = await bridge.create(event)
  $calendarStore.set(data)
}

export async function updateEvent(event: CalendarEventData): Promise<void> {
  const bridge = getCalendarBridge()

  if (!bridge) {
    return
  }
  const data = await bridge.update(event)
  $calendarStore.set(data)
}

export async function deleteEvent(id: string): Promise<void> {
  const bridge = getCalendarBridge()

  if (!bridge) {
    return
  }
  const data = await bridge.delete(id)
  $calendarStore.set(data)

  if ($selectedEventId.get() === id) {
    $selectedEventId.set(null)
  }
}

/**
 * Delete a single occurrence of a recurring series:
 * Adds the occurrence's start instant/date to the master event's exdates.
 */
export async function deleteRecurringOccurrence(masterId: string, occurrenceStart: string | number): Promise<void> {
  const store = $calendarStore.get()
  const master = store.events.find(ev => ev.id === masterId)

  if (!master) {
    return
  }

  const exdates = [...master.exdates, occurrenceStart]
  await updateEvent({ ...master, exdates })
}

/**
 * Edit a single occurrence of a recurring series:
 * Creates an override event (linked via masterId and overrideOf) with the
 * patched fields, and leaves the master's exdates alone (the override's
 * presence replaces the occurrence in expansion).
 */
export async function editRecurringOccurrence(
  masterId: string,
  occurrenceStart: string | number,
  patch: Partial<CalendarEventData>
): Promise<void> {
  const store = $calendarStore.get()
  const master = store.events.find(ev => ev.id === masterId)

  if (!master) {
    return
  }

  const overrideId = `ov-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`

  const overrideEvent: CalendarEventData = {
    ...master,
    ...patch,
    id: overrideId,
    masterId,
    overrideOf: occurrenceStart,
    recur: null,
    exdates: []
  }

  await updateEvent(overrideEvent)
}

export async function toggleCalendarVisibility(calendarId: string): Promise<void> {
  const bridge = getCalendarBridge()

  if (!bridge) {
    return
  }
  const current = $calendarStore.get()

  const updated = current.calendars.map(cal => (cal.id === calendarId ? { ...cal, visible: !cal.visible } : cal))

  const data = await bridge.setCalendars(updated)
  $calendarStore.set(data)
}

export async function addCalendar(name: string, color: string): Promise<void> {
  const bridge = getCalendarBridge()

  if (!bridge) {
    return
  }
  const current = $calendarStore.get()
  const id = `cal-${Date.now().toString(36)}`
  const updated = [...current.calendars, { id, name, color, visible: true }]
  const data = await bridge.setCalendars(updated)
  $calendarStore.set(data)
}

export async function deleteCalendar(calendarId: string): Promise<void> {
  const bridge = getCalendarBridge()

  if (!bridge) {
    return
  }
  const current = $calendarStore.get()
  const updated = current.calendars.filter(cal => cal.id !== calendarId)
  const data = await bridge.setCalendars(updated)
  $calendarStore.set(data)
}

export async function exportIcs(): Promise<{ ok: boolean; path: string | null }> {
  const bridge = getCalendarBridge()

  if (!bridge) {
    return { ok: false, path: null }
  }

  return bridge.exportIcs()
}

export async function importIcs(): Promise<{ imported: number; skipped: number; path: string | null }> {
  const bridge = getCalendarBridge()

  if (!bridge) {
    return { imported: 0, skipped: 0, path: null }
  }
  const res = await bridge.importIcs()
  await refreshCalendar()

  return res
}

// ---------------------------------------------------------------------------
// Navigation actions
// ---------------------------------------------------------------------------

export function jumpToday(): void {
  $activeDate.set(new Date())
}

export function navigateNext(): void {
  const cur = $activeDate.get()
  const mode = $viewMode.get()
  const next = new Date(cur.getTime())

  if (mode === 'day') {
    next.setDate(next.getDate() + 1)
  } else if (mode === 'week') {
    next.setDate(next.getDate() + 7)
  } else {
    next.setMonth(next.getMonth() + 1)
  }

  $activeDate.set(next)
}

export function navigatePrev(): void {
  const cur = $activeDate.get()
  const mode = $viewMode.get()
  const prev = new Date(cur.getTime())

  if (mode === 'day') {
    prev.setDate(prev.getDate() - 1)
  } else if (mode === 'week') {
    prev.setDate(prev.getDate() - 7)
  } else {
    prev.setMonth(prev.getMonth() - 1)
  }

  $activeDate.set(prev)
}

onMount($calendarStore, () => {
  void refreshCalendar()
})
