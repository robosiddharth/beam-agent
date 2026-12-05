import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { $calendarStore } from '@/store/calendar'

import { BeamCalendarPane } from './beam-calendar-pane'

describe('BeamCalendarPane', () => {
  beforeEach(() => {
    ;(window as any).beamDesktop = {
      calendar: {
        getAll: vi.fn().mockResolvedValue({
          events: [],
          calendars: [{ id: 'personal', name: 'Personal', color: '#1a73e8', visible: true }]
        }),
        create: vi.fn(),
        update: vi.fn(),
        delete: vi.fn(),
        setCalendars: vi.fn(),
        exportIcs: vi.fn(),
        importIcs: vi.fn()
      }
    }
    $calendarStore.set({
      calendars: [{ id: 'personal', name: 'Personal', color: '#1a73e8', visible: true }],
      events: []
    })
  })

  it('renders without crashing and shows header and sidebar', () => {
    render(<BeamCalendarPane />)
    expect(screen.getByText('Today')).toBeDefined()
    expect(screen.getByText('Create event')).toBeDefined()
    expect(screen.getByText('My calendars')).toBeDefined()
  })
})
