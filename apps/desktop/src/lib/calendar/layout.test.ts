// Overlap layout: adjacency is not overlap, clusters share one width budget,
// parallel events split the day equally, and multi-day bars pack top-down.

import { describe, expect, it } from 'vitest'

import { layoutAllDayEvents, layoutDayEvents, type LayoutInput } from './layout'

function ev(id: string, start: number, end: number): LayoutInput {
  return { id, start, end }
}

describe('layoutDayEvents', () => {
  it('gives a lone event the full column', () => {
    const out = layoutDayEvents([ev('a', 540, 600)])

    expect(out[0]).toMatchObject({ id: 'a', left: 0, width: 1, column: 0, total: 1 })
  })

  it('treats adjacent events (end == next start) as non-overlapping', () => {
    const out = layoutDayEvents([ev('a', 540, 600), ev('b', 600, 660)])

    expect(out.every(p => p.total === 1 && p.width === 1)).toBe(true)
  })

  it('splits two overlapping events 50/50', () => {
    const out = layoutDayEvents([ev('a', 540, 660), ev('b', 600, 720)])

    expect(out.find(p => p.id === 'a')).toMatchObject({ left: 0, width: 0.5, total: 2 })
    expect(out.find(p => p.id === 'b')).toMatchObject({ left: 0.5, width: 0.5, total: 2 })
  })

  it('splits three stacked events into thirds', () => {
    const out = layoutDayEvents([ev('a', 540, 660), ev('b', 550, 670), ev('c', 560, 680)])

    for (const p of out) {
      expect(p.total).toBe(3)
    }
    expect(out.map(p => p.column).sort()).toEqual([0, 1, 2])
    expect(out.every(p => Math.abs(p.width - 1 / 3) < 1e-9)).toBe(true)
  })

  it('reuses a freed column instead of widening past true parallelism', () => {
    // a spans everything; b and c run inside a sequentially → 2 parallel max.
    const out = layoutDayEvents([ev('a', 540, 720), ev('b', 560, 600), ev('c', 600, 640)])

    expect(out.find(p => p.id === 'b')?.column).toBe(1)
    expect(out.find(p => p.id === 'c')?.column).toBe(1)
    expect(out.every(p => p.total === 2)).toBe(true)
  })

  it('separates disjoint clusters so each gets its own width budget', () => {
    const out = layoutDayEvents([ev('a', 540, 600), ev('b', 560, 620), ev('c', 700, 760)])

    expect(out.find(p => p.id === 'c')).toMatchObject({ width: 1, total: 1, left: 0 })
    expect(out.filter(p => p.id !== 'c').every(p => p.total === 2)).toBe(true)
  })
})

describe('layoutAllDayEvents', () => {
  it('places non-conflicting bars on row 0', () => {
    const out = layoutAllDayEvents([
      { id: 'a', startCol: 0, endCol: 2 },
      { id: 'b', startCol: 2, endCol: 4 }
    ])

    expect(out.map(p => p.row)).toEqual([0, 0])
  })

  it('stacks overlapping bars on successive rows', () => {
    const out = layoutAllDayEvents([
      { id: 'a', startCol: 0, endCol: 5 },
      { id: 'b', startCol: 1, endCol: 3 }
    ])

    expect(out.find(p => p.id === 'a')?.row).toBe(0)
    expect(out.find(p => p.id === 'b')?.row).toBe(1)
  })

  it('reuses row 0 once its columns are clear', () => {
    const out = layoutAllDayEvents([
      { id: 'a', startCol: 0, endCol: 2 },
      { id: 'b', startCol: 1, endCol: 3 }, // conflicts with a → row 1
      { id: 'c', startCol: 2, endCol: 4 } // clear of a on row 0 → row 0
    ])

    expect(out.find(p => p.id === 'c')?.row).toBe(0)
    expect(out.find(p => p.id === 'b')?.row).toBe(1)
  })

  it('orders by start then length (long bars claim rows first)', () => {
    const out = layoutAllDayEvents([
      { id: 'short', startCol: 0, endCol: 1 },
      { id: 'long', startCol: 0, endCol: 5 }
    ])

    expect(out.find(p => p.id === 'long')?.row).toBe(0)
    expect(out.find(p => p.id === 'short')?.row).toBe(1)
  })
})
