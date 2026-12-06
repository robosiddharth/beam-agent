// Recurrence semantics, proven as behavior: interval stepping, BYDAY weeks,
// COUNT/UNTIL limits, EXDATE removal, short-month/Feb-29 skips, override
// replacement and override placement. The window contract: every occurrence
// intersecting [winStart, winEnd) appears exactly once.

import { describe, expect, it } from 'vitest'

import { addDayKey, dayDiff, dayKey, parseDayKey } from './datetime'
import {
  expandAllDay,
  expandAllDayEvent,
  expandTimed,
  expandTimedEvent,
  iterateRuleStarts,
  mergeTimedOverrides,
  type TimedOccurrence
} from './recurrence'

const D = 86400000
const noon = (key: string): number => parseDayKey(key).getTime() + 12 * 3600000

function timedEvent(patch: Record<string, unknown> = {}): Parameters<typeof expandTimedEvent>[0] {
  const start = (patch.start as number) ?? noon('2026-11-10') // a Tuesday

  return {
    id: 'evt',
    calendarId: 'personal',
    title: 'T',
    notes: '',
    location: '',
    allDay: false,
    start,
    end: (start as number) + 3600000,
    recur: null,
    exdates: [],
    ...patch
  } as Parameters<typeof expandTimedEvent>[0]
}

function allDayEvent(patch: Record<string, unknown> = {}): Parameters<typeof expandAllDayEvent>[0] {
  return {
    id: 'evt',
    calendarId: 'personal',
    title: 'T',
    notes: '',
    location: '',
    allDay: true,
    start: '2026-11-10',
    end: '2026-11-11',
    recur: null,
    exdates: [],
    ...patch
  } as Parameters<typeof expandAllDayEvent>[0]
}

describe('iterateRuleStarts', () => {
  it('steps daily with INTERVAL', () => {
    const starts = iterateRuleStarts(
      { freq: 'daily', interval: 3, byDay: [], count: 0, until: null },
      noon('2026-11-10'),
      noon('2026-11-17')
    )

    expect(starts.map(ms => dayKey(new Date(ms)))).toEqual(['2026-11-10', '2026-11-13', '2026-11-16'])
  })

  it('expands weekly BYDAY within interval-spaced weeks, Monday-anchored', () => {
    // Tue Nov 10; weeks spaced 2 apart → Tue 10, Thu 12 (same week), then Tue 24.
    const starts = iterateRuleStarts(
      { freq: 'weekly', interval: 2, byDay: [2, 4], count: 0, until: null },
      noon('2026-11-10'),
      noon('2026-11-30')
    )

    expect(starts.map(ms => dayKey(new Date(ms)))).toEqual(['2026-11-10', '2026-11-12', '2026-11-24', '2026-11-26'])
  })

  it('defaults weekly BYDAY to the master weekday', () => {
    const starts = iterateRuleStarts(
      { freq: 'weekly', interval: 1, byDay: [], count: 0, until: null },
      noon('2026-11-10'),
      noon('2026-11-25')
    )

    expect(starts.every(ms => new Date(ms).getDay() === 2)).toBe(true)
  })

  it('stops at COUNT', () => {
    const starts = iterateRuleStarts(
      { freq: 'daily', interval: 1, byDay: [], count: 3, until: null },
      noon('2026-11-10'),
      noon('2026-12-10')
    )

    expect(starts).toHaveLength(3)
  })

  it('stops before UNTIL (inclusive of the UNTIL instant)', () => {
    const starts = iterateRuleStarts(
      { freq: 'daily', interval: 1, byDay: [], count: 0, until: noon('2026-11-12') },
      noon('2026-11-10'),
      noon('2026-12-10')
    )

    expect(starts.map(ms => dayKey(new Date(ms)))).toEqual(['2026-11-10', '2026-11-11', '2026-11-12'])
  })

  it('skips monthly occurrences when the day does not exist', () => {
    // Jan 31 monthly: February is skipped, March keeps the 31st.
    const starts = iterateRuleStarts(
      { freq: 'monthly', interval: 1, byDay: [], count: 0, until: null },
      noon('2026-01-31'),
      noon('2026-05-01')
    )

    expect(starts.map(ms => dayKey(new Date(ms)))).toEqual(['2026-01-31', '2026-03-31'])
  })

  it('skips Feb 29 in non-leap years', () => {
    const starts = iterateRuleStarts(
      { freq: 'yearly', interval: 1, byDay: [], count: 0, until: null },
      noon('2028-02-29'),
      noon('2032-03-01')
    )

    expect(starts.map(ms => dayKey(new Date(ms)))).toEqual(['2028-02-29', '2032-02-29'])
  })

  it('keeps the wall-clock hour through a DST change', () => {
    // Daily 9:00 across the US spring-forward (2026-03-08).
    const start = new Date(2026, 2, 7, 9).getTime()
    const starts = iterateRuleStarts(
      { freq: 'daily', interval: 1, byDay: [], count: 0, until: null },
      start,
      new Date(2026, 2, 10, 9).getTime()
    )

    expect(starts.map(ms => new Date(ms).getHours())).toEqual([9, 9, 9])
  })
})

describe('expandTimedEvent', () => {
  const winStart = noon('2026-11-09')
  const winEnd = noon('2026-11-16')

  it('passes a non-recurring event through when it intersects the window', () => {
    const out = expandTimedEvent(timedEvent(), winStart, winEnd)

    expect(out).toHaveLength(1)
    expect(out[0].end - out[0].start).toBe(3600000)
  })

  it('drops a non-recurring event outside the window', () => {
    const start = noon('2026-11-20')
    expect(expandTimedEvent(timedEvent({ start, end: start + D }), winStart, winEnd)).toHaveLength(0)
  })

  it('expands a weekly rule into the window with master duration', () => {
    const out = expandTimedEvent(
      timedEvent({ recur: { freq: 'weekly', interval: 1, byDay: [2], count: 0, until: null } }),
      winStart,
      winEnd
    )

    expect(out.map(o => dayKey(new Date(o.start)))).toEqual(['2026-11-10'])
  })

  it('removes EXDATE occurrences by start instant', () => {
    const ex = noon('2026-11-10')

    const out = expandTimedEvent(
      timedEvent({ recur: { freq: 'weekly', interval: 1, byDay: [2, 4], count: 0, until: null }, exdates: [ex] }),
      noon('2026-11-09'),
      noon('2026-11-14')
    )

    expect(out.map(o => dayKey(new Date(o.start)))).toEqual(['2026-11-12'])
  })
})

describe('expandAllDayEvent', () => {
  const winStart = '2026-11-09'
  const winEnd = '2026-11-16'

  it('keeps a multi-day master span', () => {
    const out = expandAllDayEvent(allDayEvent({ start: '2026-11-10', end: '2026-11-13' }), winStart, winEnd)

    expect(out).toEqual([{ start: '2026-11-10', end: '2026-11-13' }])
  })

  it('expands daily all-day events keeping the day length', () => {
    const out = expandAllDayEvent(
      allDayEvent({ recur: { freq: 'daily', interval: 2, byDay: [], count: 0, until: null } }),
      winStart,
      winEnd
    )

    expect(out.map(o => o.start)).toEqual(['2026-11-10', '2026-11-12', '2026-11-14'])
    expect(out.every(o => dayDiff(o.start, o.end) === 1)).toBe(true)
  })

  it('honors all-day EXDATE day keys', () => {
    const out = expandAllDayEvent(
      allDayEvent({ recur: { freq: 'daily', interval: 1, byDay: [], count: 0, until: null }, exdates: ['2026-11-11'] }),
      winStart,
      winEnd
    )

    expect(out.map(o => o.start)).toEqual(['2026-11-10', '2026-11-12', '2026-11-13', '2026-11-14', '2026-11-15'])
  })
})

describe('overrides', () => {
  const master = timedEvent({ recur: { freq: 'daily', interval: 1, byDay: [], count: 0, until: null } })

  it('replaces the pointed-at occurrence and places the override at its own time', () => {
    const override: Parameters<typeof expandTimed>[0][number] = {
      ...master,
      id: 'evt-ov',
      masterId: 'evt',
      overrideOf: noon('2026-11-11'),
      start: noon('2026-11-13'),
      end: noon('2026-11-13') + 7200000,
      recur: null
    }

    const out: TimedOccurrence[] = expandTimed([master, override], noon('2026-11-09'), noon('2026-11-16'))
    const starts = out.map(o => dayKey(new Date(o.start))).sort()

    // Master starts on the 10th (Tue); occurrences can only start on or after it.
    // The 11th occurrence is replaced; the override lands on the 13th alongside the
    // master's own 13th occurrence; rest stay daily.
    expect(starts).toEqual(['2026-11-10', '2026-11-12', '2026-11-13', '2026-11-13', '2026-11-14', '2026-11-15'])
    const moved = out.find(o => o.isOverride)
    expect(moved?.event.id).toBe('evt-ov')
    expect(moved?.overrideOf).toBe(noon('2026-11-11'))
    expect(moved?.start).toBe(noon('2026-11-13'))
  })

  it('keeps non-recurring masters working alongside their overrides', () => {
    const plain = timedEvent({ id: 'p', start: noon('2026-11-10'), end: noon('2026-11-10') + 3600000 })
    const override = {
      ...plain,
      id: 'p-ov',
      masterId: 'p',
      overrideOf: noon('2026-11-10'),
      start: noon('2026-11-12'),
      end: noon('2026-11-12') + 3600000
    }
    const out = expandTimed([plain, override], noon('2026-11-09'), noon('2026-11-16'))

    expect(out.filter(o => o.isOverride)).toHaveLength(1)
    expect(out.filter(o => !o.isOverride)).toHaveLength(0) // the original occurrence is replaced
  })

  it('drops overrides that moved outside the window and restores nothing', () => {
    const raw = [{ start: noon('2026-11-11'), end: noon('2026-11-11') + 3600000 }]
    const override = timedEvent({
      id: 'ov',
      masterId: 'evt',
      overrideOf: noon('2026-11-11'),
      start: noon('2026-12-01'),
      end: noon('2026-12-01') + 3600000
    })
    const out = mergeTimedOverrides(raw, [override], noon('2026-11-09'), noon('2026-11-16'))

    expect(out).toHaveLength(0) // replaced occurrence removed; override is elsewhere
  })
})

describe('expandAllDay (multi-master)', () => {
  it('places overrides and skips their replaced occurrences', () => {
    const master = allDayEvent({ recur: { freq: 'daily', interval: 1, byDay: [], count: 0, until: null } })
    const override = allDayEvent({
      id: 'a-ov',
      masterId: 'evt',
      overrideOf: '2026-11-12',
      start: '2026-11-14',
      end: '2026-11-15'
    })
    const out = expandAllDay([master, override], '2026-11-09', '2026-11-16')

    const starts = out.map(o => o.start).sort()
    // Master starts on the 10th. 12th replaced by override; 14th override added
    // alongside master's own 14th occurrence.
    expect(starts).toEqual(['2026-11-10', '2026-11-11', '2026-11-13', '2026-11-14', '2026-11-14', '2026-11-15'])
    const moved = out.find(o => o.isOverride)
    expect(moved?.start).toBe('2026-11-14')
  })

  it('gives each master its own override set', () => {
    const a = allDayEvent({ id: 'a', recur: { freq: 'daily', interval: 1, byDay: [], count: 0, until: null } })
    const b = allDayEvent({ id: 'b', recur: { freq: 'daily', interval: 1, byDay: [], count: 0, until: null } })
    const override = allDayEvent({
      id: 'b-ov',
      masterId: 'b',
      overrideOf: '2026-11-11',
      start: '2026-11-11',
      end: '2026-11-12'
    })
    const out = expandAllDay([a, b, override], '2026-11-10', '2026-11-13')

    // a expands daily; b's 11th is replaced by its override (same day here).
    expect(out.filter(o => !o.isOverride).map(o => [o.event.id, o.start])).toEqual([
      ['a', '2026-11-10'],
      ['a', '2026-11-11'],
      ['a', '2026-11-12'],
      ['b', '2026-11-10'],
      ['b', '2026-11-12']
    ])
    expect(out.filter(o => o.isOverride).map(o => o.event.id)).toEqual(['b-ov'])
  })
})

describe('window contract', () => {
  it('never emits an occurrence twice and always intersects the window', () => {
    const event = timedEvent({
      start: noon('2026-11-10'),
      recur: { freq: 'daily', interval: 1, byDay: [], count: 0, until: null },
      exdates: [noon('2026-11-12')]
    })

    const winStart = noon('2026-11-09')
    const winEnd = noon('2026-11-16')
    const out = expandTimedEvent(event, winStart, winEnd)

    expect(new Set(out.map(o => o.start)).size).toBe(out.length)
    expect(out.every(o => o.start < winEnd && o.end > winStart)).toBe(true)
    expect(out.map(o => dayKey(new Date(o.start)))).toEqual([
      '2026-11-10',
      '2026-11-11',
      '2026-11-13',
      '2026-11-14',
      '2026-11-15'
    ])
  })
})

describe('sanity', () => {
  it('day helpers agree with the recurrence expectations used above', () => {
    expect(dayKey(new Date(noon('2026-11-10')))).toBe('2026-11-10')
    expect(addDayKey('2026-11-10', 2)).toBe('2026-11-12')
  })
})
