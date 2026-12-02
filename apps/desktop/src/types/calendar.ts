export interface CalendarDef {
  id: string
  name: string
  color: string
  visible: boolean
}

export interface RecurRule {
  freq: 'daily' | 'weekly' | 'monthly' | 'yearly'
  /** ≥1; how many freq units between occurrences. */
  interval: number
  /** 0=Sun..6=Sat; used by weekly (and monthly-by-weekday later). */
  byDay: number[]
  /** >0 = stop after this many occurrences; 0 = unbounded. */
  count: number
  /** Epoch-ms UTC stop; occurrences must start before it. null = unbounded. */
  until: number | null
}

export interface CalendarEventData {
  id: string
  calendarId: string
  title: string
  notes: string
  location: string
  allDay: boolean
  /** 'YYYY-MM-DD' (allDay) or epoch-ms UTC (timed). */
  start: string | number
  /** Exclusive: allDay 'YYYY-MM-DD' or timed epoch-ms UTC. */
  end: string | number
  recur: RecurRule | null
  /** Occurrence starts to skip (same form as start). */
  exdates: (string | number)[]
  /** Present on override instances: the recurring master they replace. */
  masterId?: string
  /** The overridden master occurrence's start (same form as start). */
  overrideOf?: string | number
}

export interface CalendarStoreData {
  events: CalendarEventData[]
  calendars: CalendarDef[]
}
