// The datetime vocabulary: day-key identity, DST-safe arithmetic, snapping
// and the 12h display format. These are the invariants the grid relies on.

import { describe, expect, it } from 'vitest'

import {
  addDayKey,
  addMinutesMs,
  dayDiff,
  dayKey,
  fmtHour,
  fmtTime,
  isToday,
  minutesOfDay,
  parseDayKey,
  sameDay,
  snapMs,
  startOfDayMs,
  startOfWeek
} from './datetime'

describe('dayKey ↔ parseDayKey', () => {
  it('round-trips through local midnight', () => {
    const date = new Date(2026, 10, 12, 15, 42)

    expect(dayKey(date)).toBe('2026-11-12')
    expect(parseDayKey('2026-11-12').getTime()).toBe(new Date(2026, 10, 12).getTime())
  })

  it('pads single digits', () => {
    expect(dayKey(new Date(2026, 2, 5))).toBe('2026-03-05')
  })
})

describe('addDayKey', () => {
  it('crosses month and year boundaries', () => {
    expect(addDayKey('2026-11-30', 1)).toBe('2026-12-01')
    expect(addDayKey('2026-12-31', 1)).toBe('2027-01-01')
    expect(addDayKey('2026-03-01', -1)).toBe('2026-02-28')
  })

  it('keeps the wall-clock day across a DST change', () => {
    // US DST 2026: spring-forward is March 8. +1 day stays the next day.
    expect(addDayKey('2026-03-07', 1)).toBe('2026-03-08')
    expect(addDayKey('2026-03-08', 1)).toBe('2026-03-09')
  })
})

describe('dayDiff', () => {
  it('counts whole days regardless of DST shifts', () => {
    expect(dayDiff('2026-03-07', '2026-03-09')).toBe(2) // spring forward
    expect(dayDiff('2026-11-01', '2026-10-31')).toBe(-1) // fall back
    expect(dayDiff('2026-01-01', '2026-01-01')).toBe(0)
  })
})

describe('startOfWeek', () => {
  it('anchors on Monday by default', () => {
    expect(dayKey(startOfWeek(new Date(2026, 10, 12)))).toBe('2026-11-09') // Wed → Mon
    expect(startOfWeek(new Date(2026, 10, 9)).getDay()).toBe(1)
  })

  it('anchors on Sunday when asked', () => {
    expect(dayKey(startOfWeek(new Date(2026, 10, 12), 0))).toBe('2026-11-08')
  })
})

describe('snapMs', () => {
  it('rounds to the nearest 15 minutes', () => {
    expect(snapMs(new Date(2026, 10, 12, 9, 7).getTime())).toBe(new Date(2026, 10, 12, 9, 0).getTime())
    expect(snapMs(new Date(2026, 10, 12, 9, 8).getTime())).toBe(new Date(2026, 10, 12, 9, 15).getTime())
    expect(snapMs(new Date(2026, 10, 12, 9, 30).getTime(), 30)).toBe(new Date(2026, 10, 12, 9, 30).getTime())
  })
})

describe('clock helpers', () => {
  const morning = new Date(2026, 10, 12, 9, 30).getTime()

  it('formats a 12h clock with minutes only when nonzero', () => {
    expect(fmtTime(morning)).toBe('9:30 AM')
    expect(fmtTime(new Date(2026, 10, 12, 12, 0).getTime())).toBe('12 PM')
    expect(fmtTime(new Date(2026, 10, 12, 0, 5).getTime())).toBe('12:05 AM')
    expect(fmtHour(13)).toBe('1 PM')
  })

  it('derives minutes-of-day and day starts', () => {
    expect(minutesOfDay(morning)).toBe(9 * 60 + 30)
    expect(startOfDayMs(morning)).toBe(new Date(2026, 10, 12).getTime())
    expect(addMinutesMs(morning, 45)).toBe(new Date(2026, 10, 12, 10, 15).getTime())
  })

  it('compares and labels days', () => {
    expect(sameDay(morning, morning + 60000)).toBe(true)
    expect(sameDay(morning, morning + 86400000)).toBe(false)
    expect(isToday(new Date())).toBe(true)
  })
})
