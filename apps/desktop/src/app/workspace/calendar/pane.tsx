import { useStore } from '@nanostores/react'
import { useEffect, useState } from 'react'

import { $searchQuery, $viewMode, jumpToday, navigateNext, navigatePrev } from '@/store/calendar'

import type { CalendarEventData } from '../../../../electron/calendar-types'

import { CalendarHeader } from './calendar-header'
import { CalendarSidebar } from './calendar-sidebar'
import { EventEditorDialog } from './event-editor-dialog'
import { MonthGrid } from './month-grid'
import { TimeGrid } from './time-grid'

export function CalendarPane() {
  const viewMode = useStore($viewMode)

  const [editorOpen, setEditorOpen] = useState(false)

  const [editingTarget, setEditingTarget] = useState<
    (Partial<CalendarEventData> & { occurrenceStart?: string | number }) | undefined
  >(undefined)

  const handleOpenCreate = (start?: number, end?: number, allDay?: boolean, dayKeyStr?: string) => {
    setEditingTarget(
      start !== undefined
        ? {
            start: allDay && dayKeyStr ? dayKeyStr : start,
            end: allDay && dayKeyStr ? dayKeyStr : end,
            allDay: Boolean(allDay)
          }
        : undefined
    )
    setEditorOpen(true)
  }

  const handleSelectEvent = (event: CalendarEventData, occurrenceStart?: string | number) => {
    setEditingTarget({ ...event, occurrenceStart })
    setEditorOpen(true)
  }

  // Keyboard shortcuts listener (Google Calendar style)
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // Don't intercept if user is typing in an input/textarea
      const target = e.target as HTMLElement

      if (
        target.tagName === 'INPUT' ||
        target.tagName === 'TEXTAREA' ||
        target.tagName === 'SELECT' ||
        target.isContentEditable ||
        editorOpen
      ) {
        return
      }

      switch (e.key.toLowerCase()) {
        case 't':
          e.preventDefault()
          jumpToday()

          break

        case 'd':
          e.preventDefault()
          $viewMode.set('day')

          break

        case 'w':
          e.preventDefault()
          $viewMode.set('week')

          break

        case 'm':
          e.preventDefault()
          $viewMode.set('month')

          break

        case 'j':

        case 'p':
          e.preventDefault()
          navigatePrev()

          break

        case 'k':

        case 'n':
          e.preventDefault()
          navigateNext()

          break

        case 'c':
          e.preventDefault()
          handleOpenCreate()

          break

        case 'escape':
          $searchQuery.set('')

          break
      }
    }

    if (typeof window === 'undefined' || typeof window.addEventListener !== 'function') {
      return
    }

    window.addEventListener('keydown', handleKeyDown)

    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [editorOpen])

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden bg-neutral-950 text-neutral-200">
      <CalendarHeader onOpenCreate={() => handleOpenCreate()} />

      <div className="flex-1 flex overflow-hidden">
        <CalendarSidebar onOpenCreate={() => handleOpenCreate()} />

        <main className="flex-1 flex flex-col overflow-hidden relative">
          {viewMode === 'month' ? (
            <MonthGrid
              onCreateEvent={(s, e, ad, dk) => handleOpenCreate(s, e, ad, dk)}
              onSelectEvent={handleSelectEvent}
            />
          ) : (
            <TimeGrid
              onCreateEvent={(s, e, ad, dk) => handleOpenCreate(s, e, ad, dk)}
              onSelectEvent={handleSelectEvent}
            />
          )}
        </main>
      </div>

      {editorOpen && (
        <EventEditorDialog
          initial={editingTarget}
          isOpen={editorOpen}
          key={
            editingTarget?.id
              ? `${editingTarget.id}-${editingTarget.occurrenceStart ?? ''}`
              : `new-${editingTarget?.start ?? Date.now()}`
          }
          onClose={() => {
            setEditorOpen(false)
            setEditingTarget(undefined)
          }}
        />
      )}
    </div>
  )
}
