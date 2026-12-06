// Minimal iCalendar (RFC 5545) writer/reader for Beam Calendar's import/export.
// Scope is exactly the event model Beam Calendar stores (see calendar-store.ts):
// VEVENT with UTC or all-day times, our four RRULE frequencies, EXDATE,
// DURATION fallback, VALARM ignored on import (Beam keeps its own reminders).
//
// The gotchas this file exists for (all RFC 5545): CRLF line endings mandatory,
// fold at 75 OCTETS (bytes, not characters) with CRLF+space, all-day uses
// VALUE=DATE with EXCLUSIVE DTEND, a timed event without DTEND/DURATION has
// zero duration, text values escape \, \; \\ and newlines, and name:params:value
// must be split with quote awareness because parameters may contain colons.

import type { CalendarDef, CalendarEventData, RecurRule } from './calendar-store'

const CRLF = '\r\n'

/** Fold a content line at 75 octets (RFC 5545 §3.1): the first line is 75
 *  bytes; each continuation spends its first byte on a space, so continuation
 *  chunks carry 74 content bytes. Boundaries never land inside a multi-byte
 *  UTF-8 sequence — the chunk backs up to a character edge first. */
export function foldLine(line: string): string {
  const bytes = Buffer.from(line, 'utf8')

  if (bytes.byteLength <= 75) {
    return line
  }

  const parts: string[] = []
  let start = 0
  let budget = 75

  while (start < bytes.byteLength) {
    let end = Math.min(start + budget, bytes.byteLength)

    // A UTF-8 continuation byte (10xxxxxx) means we would cut mid-character.
    while (end > start + 1 && end < bytes.byteLength && (bytes[end] & 0xc0) === 0x80) {
      end--
    }
    parts.push(bytes.subarray(start, end).toString('utf8'))
    start = end
    budget = 74
  }

  return parts.map((part, index) => (index === 0 ? part : ` ${part}`)).join(CRLF)
}

export function escapeText(value: string): string {
  return value.replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n')
}

export function unescapeText(value: string): string {
  let out = ''

  for (let i = 0; i < value.length; i++) {
    const ch = value[i]

    if (ch === '\\' && i + 1 < value.length) {
      const next = value[++i]
      out += next === 'n' || next === 'N' ? '\n' : next
    } else {
      out += ch
    }
  }

  return out
}

/** 'YYYY-MM-DD' for the UTC instant, in UTC terms. */
function utcDateNumber(ms: number): string {
  const d = new Date(ms)
  const pad = (v: number): string => String(v).padStart(2, '0')

  return `${d.getUTCFullYear()}${pad(d.getUTCMonth() + 1)}${pad(d.getUTCDate())}T${pad(d.getUTCHours())}${pad(d.getUTCMinutes())}${pad(d.getUTCSeconds())}Z`
}

function parseUtcDateNumber(text: string): number {
  const m = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$/.exec(text)

  if (!m) {
    return NaN
  }

  return Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6])
}

/** All-day dates are plain 'YYYY-MM-DD'. */
function allDayDate(value: string | number): string {
  if (typeof value === 'string') {
    return value.replace(/-/g, '')
  }
  const d = new Date(value)
  const pad = (v: number): string => String(v).padStart(2, '0')

  return `${d.getUTCFullYear()}${pad(d.getUTCMonth() + 1)}${pad(d.getUTCDate())}`
}

function padDate(digits: string): string {
  return `${digits.slice(0, 4)}-${digits.slice(4, 6)}-${digits.slice(6, 8)}`
}

function rruleValue(rule: RecurRule): string {
  const parts = [`FREQ=${rule.freq.toUpperCase()}`]

  if (rule.interval > 1) {
    parts.push(`INTERVAL=${rule.interval}`)
  }

  if (rule.byDay.length > 0) {
    const names = ['SU', 'MO', 'TU', 'WE', 'TH', 'FR', 'SA']
    parts.push(`BYDAY=${rule.byDay.map(day => names[day]).join(',')}`)
  }

  if (rule.count > 0) {
    parts.push(`COUNT=${rule.count}`)
  }

  if (rule.until != null) {
    // UNTIL is a UTC date-time even when DTSTART is a DATE (RFC 5545 §3.3.10).
    const ms = typeof rule.until === 'string' ? Date.parse(`${rule.until}T23:59:59Z`) : rule.until

    if (!Number.isNaN(ms)) {
      parts.push(`UNTIL=${utcDateNumber(ms)}`)
    }
  }

  return parts.join(';')
}

function parseRrule(value: string): RecurRule | null {
  const parts = new Map<string, string>()

  for (const piece of value.split(';')) {
    const eq = piece.indexOf('=')

    if (eq > 0) {
      parts.set(piece.slice(0, eq).toUpperCase(), piece.slice(eq + 1))
    }
  }

  const freq = (parts.get('FREQ') ?? '').toLowerCase()

  if (!['daily', 'weekly', 'monthly', 'yearly'].includes(freq)) {
    return null
  }

  const names = { SU: 0, MO: 1, TU: 2, WE: 3, TH: 4, FR: 5, SA: 6 } as Record<string, number>

  const byDay = (parts.get('BYDAY') ?? '')
    .split(',')
    .map(token => names[token.trim().slice(-2).toUpperCase()])
    .filter(day => day !== undefined)

  const untilText = parts.get('UNTIL')
  const untilMs = untilText ? parseUtcDateNumber(untilText) : NaN

  return {
    freq: freq as RecurRule['freq'],
    interval: Math.max(1, Number.parseInt(parts.get('INTERVAL') ?? '1', 10) || 1),
    byDay,
    count: Math.max(0, Number.parseInt(parts.get('COUNT') ?? '0', 10) || 0),
    until: Number.isNaN(untilMs) ? null : untilMs
  }
}

/** Serialize the store's events as a VCALENDAR. Timed events are written as
 *  floating→UTC instants (we store UTC epoch ms), all-day as VALUE=DATE with
 *  exclusive DTEND. */
export function writeIcs(events: CalendarEventData[], calendars: CalendarDef[], now = Date.now()): string {
  const colorOf = new Map(calendars.map(cal => [cal.id, cal.color]))

  const lines: string[] = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Beam//Calendar//EN', 'CALSCALE:GREGORIAN']

  for (const event of events) {
    lines.push('BEGIN:VEVENT')
    lines.push(`UID:${event.id}@beam.calendar`)
    lines.push(`DTSTAMP:${utcDateNumber(now)}`)
    lines.push(`SUMMARY:${escapeText(event.title || '(no title)')}`)

    if (event.notes) {
      lines.push(`DESCRIPTION:${escapeText(event.notes)}`)
    }

    if (event.location) {
      lines.push(`LOCATION:${escapeText(event.location)}`)
    }

    if (event.allDay) {
      lines.push(`DTSTART;VALUE=DATE:${allDayDate(event.start)}`)
      lines.push(`DTEND;VALUE=DATE:${allDayDate(event.end)}`)
    } else {
      const start = typeof event.start === 'number' ? event.start : Date.parse(event.start)
      const end = typeof event.end === 'number' ? event.end : Date.parse(event.end)
      lines.push(`DTSTART:${utcDateNumber(start)}`)
      lines.push(`DTEND:${utcDateNumber(end)}`)
    }

    if (event.recur) {
      lines.push(`RRULE:${rruleValue(event.recur)}`)
    }

    for (const ex of event.exdates) {
      const value = event.allDay ? allDayDate(ex) : utcDateNumber(ex as number)
      lines.push(`EXDATE${event.allDay ? ';VALUE=DATE' : ''}:${value}`)
    }

    if (colorOf.get(event.calendarId)) {
      lines.push(`CATEGORIES:${colorOf.get(event.calendarId)}`)
    }
    lines.push('END:VEVENT')
  }

  lines.push('END:VCALENDAR')

  return lines.map(foldLine).join(CRLF) + CRLF
}

interface IcsLine {
  name: string
  params: Map<string, string>
  value: string
}

/** Unfold (CRLF + whitespace continuation) and split name;params:value with
 *  quote awareness — a TZID="America/New_York" parameter contains no colon but
 *  a quoted value could, so scan outside quotes only. */
function unfoldAndSplit(raw: string): IcsLine[] {
  const unfolded = raw.replace(/\r\n[ \t]/g, '').replace(/\n[ \t]/g, '')
  const lines: IcsLine[] = []

  for (const rawLine of unfolded.split(/\r\n|\n/)) {
    if (!rawLine) {
      continue
    }
    const colon = findUnquoted(rawLine, ':')

    if (colon < 0) {
      continue
    }

    const head = rawLine.slice(0, colon)
    const semi = findUnquoted(head, ';')
    const name = (semi < 0 ? head : head.slice(0, semi)).toUpperCase()
    const params = new Map<string, string>()

    if (semi >= 0) {
      for (const pair of splitUnquoted(head.slice(semi + 1), ';')) {
        const eq = pair.indexOf('=')

        if (eq > 0) {
          params.set(pair.slice(0, eq).toUpperCase(), pair.slice(eq + 1).replace(/^"|"$/g, ''))
        }
      }
    }

    lines.push({ name, params, value: rawLine.slice(colon + 1) })
  }

  return lines
}

function findUnquoted(text: string, ch: string): number {
  let quoted = false

  for (let i = 0; i < text.length; i++) {
    if (text[i] === '"') {
      quoted = !quoted
    } else if (text[i] === ch && !quoted) {
      return i
    }
  }

  return -1
}

function splitUnquoted(text: string, ch: string): string[] {
  const out: string[] = []
  let start = 0
  let quoted = false

  for (let i = 0; i < text.length; i++) {
    if (text[i] === '"') {
      quoted = !quoted
    } else if (text[i] === ch && !quoted) {
      out.push(text.slice(start, i))
      start = i + 1
    }
  }

  out.push(text.slice(start))

  return out
}

/** ISO-8601 duration (e.g. PT1H30M, P2D) → milliseconds; negative/invalid → NaN. */
export function parseDurationMs(value: string): number {
  const m = /^([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$/.exec(value.trim().toUpperCase())

  if (!m) {
    return NaN
  }
  const weeks = +(m[2] ?? 0) * 7 * 86400000
  const days = +(m[3] ?? 0) * 86400000
  const hours = +(m[4] ?? 0) * 3600000
  const minutes = +(m[5] ?? 0) * 60000
  const seconds = +(m[6] ?? 0) * 1000
  const total = weeks + days + hours + minutes + seconds

  return m[1] === '-' ? -total : total
}

export interface ParsedIcsEvent {
  event: CalendarEventData
}

/** Parse a VCALENDAR into Beam events. Times: UTC (`Z`) parsed exactly; all-day
 *  DATE values parsed as dates; TZID and floating date-times are read as local
 *  wall time (Beam v1 stores floating time — the TZID is honored as a wall
 *  time in the viewer's zone, never silently shifted). Unsupported pieces
 *  (multiple RRULEs, RDATE, VALARM, non-VEVENT components) are skipped, not
 *  errors — import keeps what it understands. */
export function parseIcs(raw: string): { events: CalendarEventData[]; skipped: number } {
  const lines = unfoldAndSplit(raw)
  const events: CalendarEventData[] = []
  let skipped = 0
  let current: (Partial<CalendarEventData> & { uid?: string; utcForms?: string[]; exdateTexts: string[] }) | null = null
  let inEvent = false

  const flush = (): void => {
    if (!inEvent || !current) {
      return
    }

    if (current.start === undefined) {
      skipped++
    } else {
      events.push({
        id: current.uid ? current.uid.replace(/@beam\.calendar$/, '') : `ics-${Date.now()}-${events.length}`,
        calendarId: 'imported',
        title: current.title ?? '',
        notes: current.notes ?? '',
        location: current.location ?? '',
        allDay: current.allDay ?? false,
        start: current.start,
        end: current.end ?? (current.allDay ? nextDay(current.start as string) : (current.start as number) + 1800000),
        recur: current.recur ?? null,
        exdates: current.exdateTexts.flatMap(parseExdate)
      })
    }

    current = null
    inEvent = false
  }

  for (const line of lines) {
    if (line.name === 'BEGIN' && line.value.toUpperCase() === 'VEVENT') {
      flush()
      inEvent = true
      current = { exdateTexts: [] }
    } else if (line.name === 'END' && line.value.toUpperCase() === 'VEVENT') {
      flush()
    } else if (inEvent && current) {
      switch (line.name) {
        case 'UID':
          current.uid = line.value

          break

        case 'SUMMARY':
          current.title = unescapeText(line.value)

          break

        case 'DESCRIPTION':
          current.notes = unescapeText(line.value)

          break

        case 'LOCATION':
          current.location = unescapeText(line.value)

          break
        case 'RRULE': {
          // Multiple RRULEs are undefined behavior in RFC 5545 — keep the first.
          if (!current.recur) {
            current.recur = parseRrule(line.value)
          }

          break
        }

        case 'EXDATE':
          current.exdateTexts.push(line.value)

          break
        case 'DTSTART': {
          const parsed = parseDateTime(line)
          current.allDay = parsed.allDay
          current.start = parsed.value

          break
        }

        case 'DTEND': {
          const parsed = parseDateTime(line)
          current.end = parsed.value

          break
        }

        case 'DURATION': {
          const ms = parseDurationMs(line.value)

          if (!Number.isNaN(ms) && current.start !== undefined && typeof current.start === 'number') {
            current.end = current.start + ms
          }

          break
        }

        default:
          break
      }
    }
  }

  flush()

  return { events, skipped }
}

function nextDay(date: string): string {
  const [y, m, d] = date.split('-').map(Number)
  const next = new Date(Date.UTC(y, m - 1, d))
  next.setUTCDate(next.getUTCDate() + 1)

  return `${next.getUTCFullYear()}-${String(next.getUTCMonth() + 1).padStart(2, '0')}-${String(next.getUTCDate()).padStart(2, '0')}`
}

function parseExdate(text: string): (string | number)[] {
  return text
    .split(',')
    .map(part => part.trim())
    .filter(Boolean)
    .map(part => (/^\d{8}$/.test(part) ? padDate(part) : parseUtcDateNumber(part)))
    .filter(value => !Number.isNaN(value))
}

function parseDateTime(line: IcsLine): { allDay: boolean; value: string | number } {
  const value = line.value.trim()

  if (line.params.get('VALUE') === 'DATE' || /^\d{8}$/.test(value)) {
    return { allDay: true, value: padDate(value.slice(0, 8)) }
  }

  if (value.endsWith('Z')) {
    const ms = parseUtcDateNumber(value)

    if (!Number.isNaN(ms)) {
      return { allDay: false, value: ms }
    }
  }

  // Floating (and TZID-local, read as the same wall time — see file comment).
  // The RFC-forbidden UTC-offset form (…T…-0800) is rejected by this regex and
  // the event is skipped rather than silently shifted.
  const local = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})$/.exec(value)

  if (local) {
    return {
      allDay: false,
      value: new Date(+local[1], +local[2] - 1, +local[3], +local[4], +local[5], +local[6]).getTime()
    }
  }

  return { allDay: false, value: NaN }
}
