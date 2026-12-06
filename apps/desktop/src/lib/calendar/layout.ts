// Beam Calendar's overlap layout — how side-by-side events get their share of
// the day column. Google's classic approach, kept simple for v1:
//
// Timed events: sort by start, group into CLUSTERS of events connected by
// overlap (an event ending exactly when the next starts is NOT overlap —
// end <= start means adjacent, not colliding), then assign greedy columns
// within a cluster and give every member equal width = 1/max-parallel.
//
// All-day/multi-day bars: first-fit row packing — each bar takes the lowest
// row where no already-placed bar overlaps it on any day it spans.

export interface LayoutInput {
  id: string
  /** Minutes since midnight (or arbitrary shared unit — only ordering matters). */
  start: number
  /** Exclusive end; end <= next.start is adjacent, never overlapping. */
  end: number
}

export interface Positioned {
  id: string
  start: number
  end: number
  /** 0..1 within the day column. */
  left: number
  width: number
  /** Depth index (0..parallelCount-1) for z-order/tail trimming. */
  column: number
  /** How many events run in parallel at this event's peak. */
  total: number
}

/** Equal-width overlap layout (Google Calendar look). */
export function layoutDayEvents(events: LayoutInput[]): Positioned[] {
  const sorted = [...events].sort((a, b) => a.start - b.start || a.end - b.end)
  const out: Positioned[] = []

  // 1. Cluster: split where a later event starts at/after the max end seen so
  //    far — clusters are maximal groups that actually share time.
  let cluster: LayoutInput[] = []
  let clusterEnd = -Infinity

  const flush = (): void => {
    if (cluster.length === 0) {
      return
    }
    out.push(...layoutCluster(cluster))
    cluster = []
    clusterEnd = -Infinity
  }

  for (const event of sorted) {
    if (cluster.length > 0 && event.start >= clusterEnd) {
      flush()
    }
    cluster.push(event)
    clusterEnd = Math.max(clusterEnd, event.end)
  }

  flush()

  return out
}

function layoutCluster(cluster: LayoutInput[]): Positioned[] {
  if (cluster.length === 0) {
    return []
  }

  // 2. Greedy columns: each event takes the first column whose last event
  //    ended (or is ending) by this event's start.
  const columnEnds: number[] = []
  const columnOf = new Map<string, number>()

  for (const event of cluster) {
    let column = columnEnds.findIndex(end => end <= event.start)

    if (column === -1) {
      column = columnEnds.length
      columnEnds.push(event.end)
    } else {
      columnEnds[column] = event.end
    }

    columnOf.set(event.id, column)
  }

  // 3. Equal width: every member spans 1/parallelCount. The count for each
  //    event is the deepest stack among events it overlaps — approximated by
  //    the cluster's column count, which is what the classic algorithm uses.
  const total = columnEnds.length

  return cluster.map(event => ({
    id: event.id,
    start: event.start,
    end: event.end,
    column: columnOf.get(event.id) ?? 0,
    total,
    left: (columnOf.get(event.id) ?? 0) / total,
    width: 1 / total
  }))
}

// ---------------------------------------------------------------------------
// All-day lane: first-fit rows over a N-day grid
// ---------------------------------------------------------------------------

export interface AllDayInput {
  id: string
  /** Start day column index (0-based within the visible range). */
  startCol: number
  /** Exclusive end column index (startCol + span days). */
  endCol: number
}

export interface AllDayPlaced {
  id: string
  row: number
  startCol: number
  endCol: number
}

/** Multi-day bars pack top-down: a bar takes the lowest row where no placed
 *  bar occupies any of its columns. Row count drives the lane's height. */
export function layoutAllDayEvents(events: AllDayInput[]): AllDayPlaced[] {
  const sorted = [...events].sort((a, b) => a.startCol - b.startCol || b.endCol - a.endCol)
  /** occupied[row] = list of [startCol, endCol) blocks */
  const rows: Array<Array<[number, number]>> = []
  const out: AllDayPlaced[] = []

  for (const event of sorted) {
    const fits = (row: Array<[number, number]>): boolean =>
      !row.some(([start, end]) => event.startCol < end && event.endCol > start)

    let rowIndex = rows.findIndex(fits)

    if (rowIndex === -1) {
      rowIndex = rows.length
      rows.push([])
    }

    rows[rowIndex].push([event.startCol, event.endCol])
    out.push({ id: event.id, row: rowIndex, startCol: event.startCol, endCol: event.endCol })
  }

  return out
}
