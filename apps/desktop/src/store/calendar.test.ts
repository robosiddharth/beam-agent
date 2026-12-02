import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { CalendarStoreData } from '@/types/calendar'

import {
  $activeDate,
  $calendarStore,
  $selectedEventId,
  $viewMode,
  createEvent,
  deleteEvent,
  deleteRecurringOccurrence,
  editRecurringOccurrence,
  jumpToday,
  navigateNext,
  navigatePrev,
  refreshCalendar,
  toggleCalendarVisibility,
  updateEvent
} from './calendar'

const MOCK_STORE: CalendarStoreData = {
  calendars: [
    { id: 'personal', name: 'Personal', color: '#1a73e8', visible: true },
    { id: 'work', name: 'Work', color: '#33b679', visible: false }
  ],
  events: [
    {
      id: 'evt-1',
      calendarId: 'personal',
      title: 'Standup',
      notes: '',
      location: '',
      allDay: false,
      start: Date.UTC(2026, 10, 12, 9, 30),
      end: Date.UTC(2026, 10, 12, 10, 0),
      recur: { freq: 'daily', interval: 1, byDay: [], count: 0, until: null },
      exdates: []
    }
  ]
}

function mockBridge(overrides: Record<string, unknown> = {}) {
  const b = {
    getAll: vi.fn().mockResolvedValue(MOCK_STORE),
    create: vi.fn().mockImplementation((ev: unknown) =>
      Promise.resolve({
        ...MOCK_STORE,
        events: [...MOCK_STORE.events, { id: 'evt-new', ...(ev as Record<string, unknown>) }]
      })
    ),
    update: vi.fn().mockImplementation((ev: { id: string }) =>
      Promise.resolve({
        ...MOCK_STORE,
        events: MOCK_STORE.events.map(e => (e.id === ev.id ? ev : e))
      })
    ),
    delete: vi.fn().mockImplementation((id: string) =>
      Promise.resolve({
        ...MOCK_STORE,
        events: MOCK_STORE.events.filter(e => e.id !== id)
      })
    ),
    setCalendars: vi.fn().mockImplementation((cals: unknown) =>
      Promise.resolve({ ...MOCK_STORE, calendars: cals })
    ),
    exportIcs: vi.fn().mockResolvedValue({ ok: true, path: '/tmp/cal.ics' }),
    importIcs: vi.fn().mockResolvedValue({ imported: 5, skipped: 0, path: '/tmp/import.ics' }),
    ...overrides
  }

  vi.stubGlobal('window', { ...window, beamDesktop: { calendar: b } })
  return b
}

describe('calendar store', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    $calendarStore.set({ events: [], calendars: [] })
    $selectedEventId.set(null)
  })

  it('refreshes store from bridge', async () => {
    mockBridge()
    await refreshCalendar()
    expect($calendarStore.get().events).toHaveLength(1)
    expect($calendarStore.get().calendars).toHaveLength(2)
  })

  it('creates an event', async () => {
    const bridge = mockBridge()
    await createEvent({
      calendarId: 'personal',
      title: 'Planning',
      notes: '',
      location: '',
      allDay: false,
      start: 1000,
      end: 2000,
      recur: null,
      exdates: []
    })
    expect(bridge.create).toHaveBeenCalled()
    expect($calendarStore.get().events).toHaveLength(2)
  })

  it('deletes an event and clears selection', async () => {
    const bridge = mockBridge()
    $selectedEventId.set('evt-1')
    await deleteEvent('evt-1')
    expect(bridge.delete).toHaveBeenCalledWith('evt-1')
    expect($selectedEventId.get()).toBeNull()
  })

  it('deletes a single recurring occurrence by adding to master exdates', async () => {
    const bridge = mockBridge()
    await refreshCalendar()
    await deleteRecurringOccurrence('evt-1', Date.UTC(2026, 10, 13, 9, 30))
    expect(bridge.update).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'evt-1',
        exdates: [Date.UTC(2026, 10, 13, 9, 30)]
      })
    )
  })

  it('edits a single recurring occurrence by creating an override event', async () => {
    const bridge = mockBridge()
    await refreshCalendar()
    await editRecurringOccurrence('evt-1', Date.UTC(2026, 10, 13, 9, 30), {
      title: 'Standup (Moved)'
    })
    expect(bridge.update).toHaveBeenCalledWith(
      expect.objectContaining({
        masterId: 'evt-1',
        overrideOf: Date.UTC(2026, 10, 13, 9, 30),
        title: 'Standup (Moved)',
        recur: null
      })
    )
  })

  it('toggles calendar visibility', async () => {
    const bridge = mockBridge()
    await refreshCalendar()
    await toggleCalendarVisibility('personal')
    expect(bridge.setCalendars).toHaveBeenCalledWith(
      expect.arrayContaining([
        expect.objectContaining({ id: 'personal', visible: false })
      ])
    )
  })

  it('navigates next/prev and jumps to today', () => {
    $activeDate.set(new Date(2026, 10, 12))
    $viewMode.set('week')
    navigateNext()
    expect($activeDate.get().getDate()).toBe(19)
    navigatePrev()
    expect($activeDate.get().getDate()).toBe(12)

    $viewMode.set('day')
    navigateNext()
    expect($activeDate.get().getDate()).toBe(13)

    jumpToday()
    const now = new Date()
    expect($activeDate.get().getDate()).toBe(now.getDate())
  })
})
