// Beam Calendar's date/time vocabulary — all local-wall-time on purpose
// (floating, honest v1: an event at 9 AM means 9 AM where the user is).
// Day keys are the all-day event form ('YYYY-MM-DD') and the grid's identity
// for a day; timed instants are epoch-ms UTC as stored in the calendar store.

export type DayKey = string // 'YYYY-MM-DD'

export function dayKey(date: Date): DayKey {
  const pad = (value: number): string => String(value).padStart(2, '0')

  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** Local midnight of a day key. */
export function parseDayKey(key: DayKey): Date {
  const [y, m, d] = key.split('-').map(Number)

  return new Date(y, m - 1, d)
}

export function addDayKey(key: DayKey, days: number): DayKey {
  const date = parseDayKey(key)
  date.setDate(date.getDate() + days)

  return dayKey(date)
}

/** Whole days from a to b (b - a; DST-safe via local noon arithmetic). */
export function dayDiff(a: DayKey, b: DayKey): number {
  const noonOf = (key: DayKey): number => {
    const date = parseDayKey(key)
    date.setHours(12)

    return date.getTime()
  }

  return Math.round((noonOf(b) - noonOf(a)) / 86400000)
}

/** 0 = Sunday, 1 = Monday (Google's default). */
export function startOfWeek(date: Date, weekStart: 0 | 1 = 1): Date {
  const out = new Date(date.getFullYear(), date.getMonth(), date.getDate())
  const offset = (out.getDay() - weekStart + 7) % 7
  out.setDate(out.getDate() - offset)

  return out
}

/** Round an instant to the nearest step (default 15 min) for drag/resize. */
export function snapMs(ms: number, stepMinutes = 15): number {
  const step = stepMinutes * 60000

  return Math.round(ms / step) * step
}

export const MINUTES_IN_DAY = 24 * 60

/** Minutes since local midnight of the given instant. */
export function minutesOfDay(ms: number): number {
  const date = new Date(ms)

  return date.getHours() * 60 + date.getMinutes()
}

/** Local midnight of the instant's day, as ms. */
export function startOfDayMs(ms: number): number {
  const date = new Date(ms)
  date.setHours(0, 0, 0, 0)

  return date.getTime()
}

/** ms + n minutes, DST-ignorant (adds real elapsed minutes — drag math). */
export function addMinutesMs(ms: number, minutes: number): number {
  return ms + minutes * 60000
}

export function sameDay(a: number, b: number): boolean {
  return dayKey(new Date(a)) === dayKey(new Date(b))
}

export function isToday(date: Date): boolean {
  return dayKey(date) === dayKey(new Date())
}

// ---------------------------------------------------------------------------
// Display formatting (12h clock, Google-like labels; plain English v1)
// ---------------------------------------------------------------------------

export function fmtTime(ms: number): string {
  const date = new Date(ms)
  const minutes = date.getHours() * 60 + date.getMinutes()
  const h24 = Math.floor(minutes / 60)
  const m = minutes % 60
  const ampm = h24 < 12 ? 'AM' : 'PM'
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12

  return m === 0 ? `${h12} ${ampm}` : `${h12}:${String(m).padStart(2, '0')} ${ampm}`
}

export function fmtHour(h24: number): string {
  const ampm = h24 < 12 ? 'AM' : 'PM'
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12

  return `${h12} ${ampm}`
}

/** Interval label for the event editor: "9:30 AM – 10:00 AM". */
export function fmtRange(startMs: number, endMs: number): string {
  return `${fmtTime(startMs)} – ${fmtTime(endMs)}`
}

export const MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December'
]

export const DAY_NAMES = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

export function fmtMonthLabel(date: Date): string {
  return `${MONTH_NAMES[date.getMonth()]} ${date.getFullYear()}`
}

export function fmtDayHeading(date: Date): string {
  return `${DAY_NAMES[date.getDay()]} ${date.getDate()}`
}

export function fmtShortDay(date: Date): string {
  return ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][date.getDay()]
}
