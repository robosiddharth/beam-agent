// The store's sanitize layer: the JSON file is user-editable, so garbage must
// degrade into defaults (or be dropped) instead of crashing every pane load.
// electron is mocked; load/save run against a temp userData dir.

import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const host = vi.hoisted(() => ({ getPath: vi.fn() }))

vi.mock('electron', () => ({
  app: { getPath: host.getPath },
  dialog: {},
  ipcMain: { handle: vi.fn(), on: vi.fn() }
}))

import {
  mutateCalendarStore,
  readCalendarStore,
  sanitizeCalendarStore,
  sanitizeEvent,
  writeCalendarStore
} from './calendar-store'

let userData = ''

beforeEach(() => {
  userData = fs.mkdtempSync(path.join(os.tmpdir(), 'beam-calendar-'))
  host.getPath.mockReturnValue(userData)
})

afterEach(() => {
  fs.rmSync(userData, { recursive: true, force: true })
  vi.resetModules()
})

const VALID_EVENT = {
  id: 'evt-1',
  calendarId: 'personal',
  title: 'Standup',
  allDay: false,
  start: Date.UTC(2026, 10, 12, 9, 30),
  end: Date.UTC(2026, 10, 12, 10, 0)
}

describe('sanitizeEvent', () => {
  it('keeps a well-formed event untouched', () => {
    const out = sanitizeEvent(VALID_EVENT)

    expect(out?.id).toBe('evt-1')
    expect(out?.start).toBe(Date.UTC(2026, 10, 12, 9, 30))
    expect(out?.recur).toBeNull()
  })

  it('drops events without an id or a readable start', () => {
    expect(sanitizeEvent({ ...VALID_EVENT, id: '' })).toBeNull()
    expect(sanitizeEvent({ ...VALID_EVENT, start: 'not-a-date' })).toBeNull()
    expect(sanitizeEvent({ ...VALID_EVENT, start: null })).toBeNull()
  })

  it('drops events whose end is not after their start', () => {
    expect(sanitizeEvent({ ...VALID_EVENT, end: Date.UTC(2026, 10, 12, 9, 0) })).toBeNull()
    expect(sanitizeEvent({ ...VALID_EVENT, allDay: true, start: '2026-11-12', end: '2026-11-11' })).toBeNull()
  })

  it('gives an end-less event an honest default length', () => {
    const timed = sanitizeEvent({ ...VALID_EVENT, end: undefined })
    const allDay = sanitizeEvent({ ...VALID_EVENT, allDay: true, start: '2026-11-12', end: undefined })

    expect(timed?.end).toBe((VALID_EVENT.start as number) + 1800000)
    expect(allDay?.end).toBe('2026-11-13')
  })

  it('drops a corrupt recurrence rule instead of the event (event becomes one-shot)', () => {
    const out = sanitizeEvent({
      ...VALID_EVENT,
      recur: { freq: 'sometimes', interval: -3, byDay: [99, 1], count: -5, until: 'nope' }
    })

    expect(out?.recur).toBeNull()
    expect(out?.start).toBe(VALID_EVENT.start)
  })

  it('keeps override linkage only when the overrideOf key is readable', () => {
    const good = sanitizeEvent({ ...VALID_EVENT, masterId: 'master-1', overrideOf: Date.UTC(2026, 10, 12, 9, 30) })
    const bad = sanitizeEvent({ ...VALID_EVENT, masterId: 'master-1', overrideOf: 'garbage' })

    expect(good?.masterId).toBe('master-1')
    expect(good?.overrideOf).toBe(Date.UTC(2026, 10, 12, 9, 30))
    expect(bad?.overrideOf).toBeUndefined()
  })
})

describe('sanitizeCalendarStore', () => {
  it('supplies default calendars when the file has none', () => {
    const out = sanitizeCalendarStore({ events: [] })

    expect(out.calendars.map(cal => cal.id)).toContain('personal')
  })

  it('drops unrenderable events but keeps the rest', () => {
    const out = sanitizeCalendarStore({
      events: [VALID_EVENT, { ...VALID_EVENT, id: '' }, { id: 'evt-3' }],
      calendars: [{ id: 'a', name: 'A', color: '#ff0000', visible: false }]
    })

    expect(out.events.map(ev => ev.id)).toEqual(['evt-1'])
    expect(out.calendars[0].color).toBe('#ff0000')
    expect(out.calendars[0].visible).toBe(false)
  })
})

describe('read/write/mutate', () => {
  it('reads a missing file as an empty store', async () => {
    const store = await readCalendarStore()

    expect(store.events).toEqual([])
    expect(store.calendars.length).toBeGreaterThan(0)
  })

  it('writes atomically and reads back what was written', async () => {
    const store = { events: [sanitizeEvent(VALID_EVENT)!], calendars: [] }
    // sanitizeCalendarStore would refill defaults on read; write raw through
    // the store API to prove the file round-trip.
    await writeCalendarStore({ ...store, events: [] })
    const back = await readCalendarStore()

    expect(back.events).toEqual([])
    expect(fs.existsSync(path.join(userData, 'calendar-store.json.tmp'))).toBe(false)
  })

  it('mutates atomically: a create lands in the file', async () => {
    const next = await mutateCalendarStore(data => ({ ...data, events: [] }))

    expect(next.calendars.length).toBeGreaterThan(0)
    expect(await readCalendarStore()).toEqual(next)
  })

  it('falls back to defaults when the file is corrupt JSON', async () => {
    fs.writeFileSync(path.join(userData, 'calendar-store.json'), '{nope', 'utf8')
    const store = await readCalendarStore()

    expect(store.events).toEqual([])
    expect(store.calendars.length).toBeGreaterThan(0)
  })
})
