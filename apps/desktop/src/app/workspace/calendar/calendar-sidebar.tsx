import { useStore } from '@nanostores/react'
import { useState } from 'react'

import { Codicon } from '@/components/ui/codicon'
import {
  $calendarStore,
  addCalendar,
  deleteCalendar,
  exportIcs,
  importIcs,
  toggleCalendarVisibility
} from '@/store/calendar'

import { DEFAULT_CALENDAR_COLORS } from '../../../../electron/calendar-types'

import { MiniCalendar } from './mini-calendar'

interface CalendarSidebarProps {
  onOpenCreate: () => void
}

export function CalendarSidebar({ onOpenCreate }: CalendarSidebarProps) {
  const store = useStore($calendarStore)
  const [showAddCal, setShowAddCal] = useState(false)
  const [newCalName, setNewCalName] = useState('')
  const [newCalColor, setNewCalColor] = useState<string>(DEFAULT_CALENDAR_COLORS[0])
  const [statusMsg, setStatusMsg] = useState<string | null>(null)

  const handleAddCalendar = async () => {
    if (!newCalName.trim()) {
      return
    }
    await addCalendar(newCalName.trim(), newCalColor)
    setNewCalName('')
    setShowAddCal(false)
  }

  const handleExport = async () => {
    const res = await exportIcs()

    if (res.ok && res.path) {
      setStatusMsg(`Exported to ${res.path.split(/[/\\]/).pop()}`)
      setTimeout(() => setStatusMsg(null), 4000)
    }
  }

  const handleImport = async () => {
    const res = await importIcs()

    if (res.imported > 0 || res.path) {
      setStatusMsg(`Imported ${res.imported} events (${res.skipped} skipped)`)
      setTimeout(() => setStatusMsg(null), 4000)
    }
  }

  return (
    <aside className="w-64 border-r border-neutral-800 flex flex-col bg-neutral-900/60 select-none overflow-y-auto">
      {/* Create Button */}
      <div className="p-3">
        <button
          className="w-full flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-medium text-sm shadow-md transition-all active:scale-[0.98]"
          onClick={onOpenCreate}
          type="button"
        >
          <Codicon className="text-base" name="add" />
          <span>Create event</span>
        </button>
      </div>

      {/* Mini Calendar */}
      <MiniCalendar />

      {/* Calendars List */}
      <div className="px-3 py-2 flex-1">
        <div className="flex items-center justify-between mb-2 px-1">
          <span className="text-xs font-semibold uppercase tracking-wider text-neutral-400">My calendars</span>
          <button
            aria-label="Add calendar"
            className="p-1 rounded hover:bg-neutral-800 text-neutral-400 hover:text-neutral-200 transition-colors"
            onClick={() => setShowAddCal(prev => !prev)}
            type="button"
          >
            <Codicon className="text-xs" name={showAddCal ? 'close' : 'plus'} />
          </button>
        </div>

        {/* Add Calendar inline form */}
        {showAddCal && (
          <div className="p-2 mb-3 bg-neutral-800/80 rounded-lg border border-neutral-700/60 flex flex-col gap-2">
            <input
              autoFocus
              className="w-full px-2 py-1 text-xs bg-neutral-900 border border-neutral-700 rounded text-neutral-200 focus:outline-none focus:border-blue-500"
              onChange={e => setNewCalName(e.target.value)}
              onKeyDown={e => {
                if (e.key === 'Enter') {
                  void handleAddCalendar()
                }

                if (e.key === 'Escape') {
                  setShowAddCal(false)
                }
              }}
              placeholder="Calendar name..."
              type="text"
              value={newCalName}
            />
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1">
                {DEFAULT_CALENDAR_COLORS.slice(0, 5).map(c => (
                  <button
                    className={`w-4 h-4 rounded-full border transition-transform ${
                      newCalColor === c ? 'scale-125 border-white' : 'border-transparent'
                    }`}
                    key={c}
                    onClick={() => setNewCalColor(c)}
                    style={{ backgroundColor: c }}
                    type="button"
                  />
                ))}
              </div>
              <button
                className="px-2 py-0.5 text-xs bg-blue-600 hover:bg-blue-500 disabled:opacity-40 text-white rounded font-medium transition-colors"
                disabled={!newCalName.trim()}
                onClick={() => void handleAddCalendar()}
                type="button"
              >
                Add
              </button>
            </div>
          </div>
        )}

        <div className="flex flex-col gap-0.5">
          {store.calendars.map(cal => (
            <div
              className="group flex items-center justify-between px-2 py-1.5 rounded-md hover:bg-neutral-800/50 text-xs transition-colors"
              key={cal.id}
            >
              <label className="flex items-center gap-2.5 cursor-pointer select-none flex-1 truncate">
                <input
                  checked={cal.visible}
                  className="sr-only"
                  onChange={() => void toggleCalendarVisibility(cal.id)}
                  type="checkbox"
                />
                <span
                  className={`w-3.5 h-3.5 rounded flex items-center justify-center border transition-colors ${
                    cal.visible ? 'border-transparent' : 'border-neutral-600 bg-transparent'
                  }`}
                  style={{ backgroundColor: cal.visible ? cal.color : undefined }}
                >
                  {cal.visible && <Codicon className="text-[10px] text-white" name="check" />}
                </span>
                <span className={`truncate ${cal.visible ? 'text-neutral-200' : 'text-neutral-500'}`}>{cal.name}</span>
              </label>

              {store.calendars.length > 1 && (
                <button
                  aria-label="Delete calendar"
                  className="opacity-0 group-hover:opacity-100 p-1 hover:text-red-400 text-neutral-500 rounded transition-opacity"
                  onClick={() => void deleteCalendar(cal.id)}
                  type="button"
                >
                  <Codicon className="text-xs" name="trash" />
                </button>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* ICS Import & Export actions */}
      <div className="p-3 border-t border-neutral-800/80 flex flex-col gap-1.5 text-xs">
        {statusMsg && (
          <div className="px-2 py-1 bg-blue-950/60 border border-blue-800/60 text-blue-300 rounded text-[11px] truncate">
            {statusMsg}
          </div>
        )}
        <div className="flex items-center gap-1.5">
          <button
            className="flex-1 flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg bg-neutral-800 hover:bg-neutral-700/80 text-neutral-300 hover:text-white transition-colors"
            onClick={() => void handleImport()}
            type="button"
          >
            <Codicon className="text-xs" name="cloud-download" />
            <span>Import</span>
          </button>
          <button
            className="flex-1 flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg bg-neutral-800 hover:bg-neutral-700/80 text-neutral-300 hover:text-white transition-colors"
            onClick={() => void handleExport()}
            type="button"
          >
            <Codicon className="text-xs" name="cloud-upload" />
            <span>Export</span>
          </button>
        </div>
      </div>
    </aside>
  )
}
