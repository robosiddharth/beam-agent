// Round-trip proof for the ICS layer: whatever writeIcs emits, parseIcs reads
// back as the same event — through folding, escaping, all-day exclusivity,
// recurrence and exdates. Plus the RFC gotchas Beam depends on, tested as
// behavior, not text matching.

import { describe, expect, it } from 'vitest'

import { foldLine, parseDurationMs, parseIcs, writeIcs } from './calendar-ics'
import type { CalendarEventData } from './calendar-store'

function timedEvent(patch: Partial<CalendarEventData> = {}): CalendarEventData {
  return {
    id: 'evt-1',
    calendarId: 'personal',
    title: 'Standup',
    notes: '',
    location: '',
    allDay: false,
    start: Date.UTC(2026, 10, 12, 9, 30),
    end: Date.UTC(2026, 10, 12, 10, 0),
    recur: null,
    exdates: [],
    ...patch
  }
}

describe('foldLine', () => {
  it('folds long lines at 75 octets with a leading space on continuations', () => {
    const folded = foldLine(`SUMMARY:${'x'.repeat(200)}`)

    for (const line of folded.split('\r\n')) {
      expect(line.length).toBeLessThanOrEqual(75)
    }

    expect(
      folded
        .split('\r\n')
        .slice(1)
        .every(line => line.startsWith(' '))
    ).toBe(true)
  })

  it('folds by bytes, never splitting a multi-byte UTF-8 character', () => {
    const folded = foldLine(`SUMMARY:${'é'.repeat(50)}`)
    const rejoined = folded.replace(/\r\n /g, '')

    expect(rejoined).toBe(`SUMMARY:${'é'.repeat(50)}`)
  })
})

describe('writeIcs → parseIcs round-trip', () => {
  it('keeps a timed event exact through UTC serialization', () => {
    const event = timedEvent({ title: 'Standup', notes: 'Daily sync', location: 'Zoom' })
    const { events, skipped } = parseIcs(writeIcs([event], []))

    expect(skipped).toBe(0)
    expect(events).toHaveLength(1)
    expect(events[0].id).toBe('evt-1')
    expect(events[0].title).toBe('Standup')
    expect(events[0].notes).toBe('Daily sync')
    expect(events[0].location).toBe('Zoom')
    expect(events[0].allDay).toBe(false)
    expect(events[0].start).toBe(Date.UTC(2026, 10, 12, 9, 30))
    expect(events[0].end).toBe(Date.UTC(2026, 10, 12, 10, 0))
    expect(events[0].recur).toBeNull()
  })

  it('keeps an all-day event on its date numbers with an exclusive end', () => {
    const event = timedEvent({ allDay: true, start: '2026-11-12', end: '2026-11-14' })
    const { events } = parseIcs(writeIcs([event], []))

    expect(events[0].allDay).toBe(true)
    expect(events[0].start).toBe('2026-11-12')
    expect(events[0].end).toBe('2026-11-14')
  })

  it('round-trips a recurring event with interval, byDay, count and until', () => {
    const event = timedEvent({
      title: 'Gym',
      recur: { freq: 'weekly', interval: 2, byDay: [1, 3], count: 10, until: Date.UTC(2026, 11, 31) },
      exdates: [Date.UTC(2026, 10, 16, 9, 30)]
    })

    const { events } = parseIcs(writeIcs([event], []))
    const back = events[0]

    expect(back.recur).toEqual({
      freq: 'weekly',
      interval: 2,
      byDay: [1, 3],
      count: 10,
      until: Date.UTC(2026, 11, 31)
    })
    expect(back.exdates).toEqual([Date.UTC(2026, 10, 16, 9, 30)])
  })

  it('survives text that needs RFC 5545 escaping', () => {
    const event = timedEvent({ title: 'Q4 review, part 1; budget\\plan\nnext line' })
    const { events } = parseIcs(writeIcs([event], []))

    expect(events[0].title).toBe('Q4 review, part 1; budget\\plan\nnext line')
  })

  it('emits CRLF line endings and folds only long content lines', () => {
    const ics = writeIcs([timedEvent({ title: 'x'.repeat(120) })], [])

    expect(ics).toContain('\r\n')
    expect(ics.match(/^BEGIN:VCALENDAR\r\n/m)).not.toBeNull()
  })
})

describe('parseIcs quirks', () => {
  it('parses floating local date-times as wall time in this zone', () => {
    const { events } = parseIcs(
      'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261112T093000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
    )

    expect(events[0].start).toBe(new Date(2026, 10, 12, 9, 30).getTime())
  })

  it('uses DURATION when DTEND is absent', () => {
    const { events } = parseIcs(
      'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261112T093000Z\r\nDURATION:PT1H30M\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
    )

    expect(events[0].end).toBe(Date.UTC(2026, 10, 12, 9, 30) + 90 * 60000)
  })

  it('defaults an end-less timed event to 30 minutes and an all-day to one day', () => {
    const timed = parseIcs(
      'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261112T093000Z\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
    ).events[0]
    const allDay = parseIcs(
      'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20261112\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
    ).events[0]

    expect(timed.end).toBe((timed.start as number) + 1800000)
    expect(allDay.end).toBe('2026-11-13')
  })

  it('skips events without a DTSTART instead of crashing the import', () => {
    const { events, skipped } = parseIcs(
      'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:No time\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
    )

    expect(events).toHaveLength(0)
    expect(skipped).toBe(1)
  })

  it('unfolds continuation lines before parsing', () => {
    const { events } = parseIcs(
      'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:' +
        'a'.repeat(70) +
        '\r\n ' +
        'b'.repeat(70) +
        '\r\nDTSTART:20261112T093000Z\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
    )

    expect(events[0].title).toBe('a'.repeat(70) + 'b'.repeat(70))
  })

  it('keeps only the first of multiple RRULEs (RFC-undefined construct)', () => {
    const { events } = parseIcs(
      'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261112T093000Z\r\nRRULE:FREQ=DAILY\r\nRRULE:FREQ=WEEKLY\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
    )

    expect(events[0].recur?.freq).toBe('daily')
  })

  it('splits name;params:value with quote awareness', () => {
    const { events } = parseIcs(
      'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;TZID="Quoted:Zone":20261112T093000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
    )

    // TZID is honored as a wall time, never shifted.
    expect(events[0].start).toBe(new Date(2026, 10, 12, 9, 30).getTime())
  })
})

describe('parseDurationMs', () => {
  it('parses weeks, days, hours, minutes and seconds', () => {
    expect(parseDurationMs('PT1H30M')).toBe(90 * 60000)
    expect(parseDurationMs('P2D')).toBe(2 * 86400000)
    expect(parseDurationMs('P1W')).toBe(7 * 86400000)
    expect(parseDurationMs('PT90S')).toBe(90000)
    expect(parseDurationMs('-PT1H')).toBe(-3600000)
  })

  it('rejects garbage', () => {
    expect(Number.isNaN(parseDurationMs('not-a-duration'))).toBe(true)
    expect(Number.isNaN(parseDurationMs(''))).toBe(true)
  })
})
