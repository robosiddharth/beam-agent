import { useState } from 'react'

import { Codicon } from '@/components/ui/codicon'

interface TaskItem {
  id: string
  title: string
  project: string
  status: 'backlog' | 'in_progress' | 'in_review' | 'done'
  assignee: string
  priority: 'low' | 'medium' | 'high' | 'urgent'
  estimate: string
}

// Empty tasks - always start fresh
const INITIAL_TASKS: TaskItem[] = []

export function BeamWorkPane() {
  const [tasks, setTasks] = useState<TaskItem[]>(INITIAL_TASKS)
  const [filter, setFilter] = useState<string>('all')
  const [newTaskTitle, setNewTaskTitle] = useState('')
  const [activeTab, setActiveTab] = useState<'board' | 'list'>('board')

  const columns = [
    { id: 'backlog', label: 'Backlog', icon: 'circle-outline' },
    { id: 'in_progress', label: 'In Progress', icon: 'clock' },
    { id: 'in_review', label: 'In Review', icon: 'eye' },
    { id: 'done', label: 'Done', icon: 'pass-filled' }
  ] as const

  const filteredTasks = tasks.filter(t => (filter === 'all' ? true : t.project === filter))

  const handleAddTask = () => {
    if (!newTaskTitle.trim()) {
      return
    }

    const newTask: TaskItem = {
      id: `TSK-${Math.floor(100 + Math.random() * 900)}`,
      title: newTaskTitle.trim(),
      project: filter === 'all' ? '' : filter,
      status: 'backlog',
      assignee: '',
      priority: 'medium',
      estimate: ''
    }

    setTasks(prev => [newTask, ...prev])
    setNewTaskTitle('')
  }

  const handleMoveStatus = (taskId: string, nextStatus: TaskItem['status']) => {
    setTasks(prev => prev.map(t => (t.id === taskId ? { ...t, status: nextStatus } : t)))
  }

  return (
    <div className="flex h-full w-full flex-col bg-[var(--beam-surface-elevated,#151412)] text-(--beam-text-primary) select-none">
      {/* Top Bar */}
      <div className="px-5 py-3 border-b border-[var(--beam-border-hairline,rgba(242,237,228,0.08))] bg-[var(--beam-surface-sidebar,#1d1b18)] flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <Codicon className="text-(--beam-accent)" name="checklist" size="18px" />
            <span className="text-sm font-semibold text-(--beam-text-primary)">BEAM Work</span>
          </div>
          {tasks.length > 0 && (
            <span className="text-xs px-2 py-0.5 rounded bg-[rgba(255,176,32,0.12)] text-(--beam-accent) font-mono">
              {tasks.length} {tasks.length === 1 ? 'item' : 'items'}
            </span>
          )}
        </div>

        {/* View Toggle & Filters */}
        <div className="flex items-center gap-2">
          <div className="flex items-center bg-[rgba(242,237,228,0.05)] rounded p-0.5 border border-[rgba(242,237,228,0.08)]">
            <button
              className={`px-2 py-1 text-xs rounded transition-colors ${
                activeTab === 'board' ? 'bg-[var(--beam-accent)] text-black font-semibold' : 'text-(--beam-text-muted)'
              }`}
              onClick={() => setActiveTab('board')}
            >
              Board
            </button>
            <button
              className={`px-2 py-1 text-xs rounded transition-colors ${
                activeTab === 'list' ? 'bg-[var(--beam-accent)] text-black font-semibold' : 'text-(--beam-text-muted)'
              }`}
              onClick={() => setActiveTab('list')}
            >
              List
            </button>
          </div>
          <select
            className="text-xs bg-[var(--beam-surface-elevated,#151412)] border border-[rgba(242,237,228,0.1)] rounded px-2 py-1 text-(--beam-text-primary) outline-none"
            onChange={e => setFilter(e.target.value)}
            value={filter}
          >
            <option value="all">All Projects</option>
            <option value="BEAM Teams">BEAM Teams</option>
            <option value="Store room">Store room</option>
            <option value="BEAM Write">BEAM Write</option>
            <option value="BEAM Sheets">BEAM Sheets</option>
            <option value="BEAM Slides">BEAM Slides</option>
          </select>
        </div>
      </div>

      {/* Quick Add Bar */}
      <div className="px-5 py-2.5 bg-[rgba(242,237,228,0.02)] border-b border-[var(--beam-border-hairline,rgba(242,237,228,0.06))] flex items-center gap-2">
        <input
          className="flex-1 bg-transparent text-xs text-(--beam-text-primary) placeholder-(--beam-text-muted) outline-none"
          onChange={e => setNewTaskTitle(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && handleAddTask()}
          placeholder="Type new work item and press Enter..."
          type="text"
          value={newTaskTitle}
        />
        <button
          className="text-xs px-2.5 py-1 rounded bg-[var(--beam-accent)] text-black font-medium hover:opacity-90 transition-opacity"
          onClick={handleAddTask}
        >
          Add Task
        </button>
      </div>

      {/* Content Area */}
      <div className="flex-1 overflow-x-auto overflow-y-auto p-5">
        {activeTab === 'board' ? (
          <div className="grid grid-cols-4 gap-4 min-w-[800px] h-full">
            {columns.map(col => {
              const colTasks = filteredTasks.filter(t => t.status === col.id)

              return (
                <div
                  className="flex flex-col bg-[rgba(242,237,228,0.02)] rounded-[8px] border border-[rgba(242,237,228,0.06)] p-3"
                  key={col.id}
                >
                  <div className="flex items-center justify-between mb-3 pb-2 border-b border-[rgba(242,237,228,0.06)]">
                    <div className="flex items-center gap-2">
                      <Codicon className="text-(--beam-accent)" name={col.icon} size="14px" />
                      <span className="text-xs font-semibold text-(--beam-text-primary)">{col.label}</span>
                    </div>
                    <span className="text-[11px] text-(--beam-text-muted) font-mono">{colTasks.length}</span>
                  </div>

                  <div className="flex-1 overflow-y-auto space-y-2.5">
                    {colTasks.map(t => (
                      <div
                        className="p-3 rounded bg-[var(--beam-surface-sidebar,#1d1b18)] border border-[rgba(242,237,228,0.08)] hover:border-(--beam-accent) transition-[border-color,background-color] duration-(--beam-dur-control) ease-(--beam-ease-enter) cursor-pointer group"
                        key={t.id}
                      >
                        <div className="flex items-center justify-between text-[11px] text-(--beam-text-muted) mb-1.5 font-mono">
                          <span>{t.id}</span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] ${
                              t.priority === 'urgent'
                                ? 'bg-red-900/40 text-red-300'
                                : t.priority === 'high'
                                  ? 'bg-amber-900/40 text-amber-300'
                                  : 'bg-[rgba(242,237,228,0.08)] text-(--beam-text-muted)'
                            }`}
                          >
                            {t.priority}
                          </span>
                        </div>
                        <h4 className="text-xs text-(--beam-text-primary) font-medium mb-2.5 leading-snug">
                          {t.title}
                        </h4>
                        <div className="flex items-center justify-between text-[11px] text-(--beam-text-muted) pt-2 border-t border-[rgba(242,237,228,0.04)]">
                          {t.assignee ? (
                            <span className="text-(--beam-accent)">{t.assignee}</span>
                          ) : (
                            <span className="text-(--beam-text-muted)/50 text-[11px]">Unassigned</span>
                          )}
                          <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                            {col.id !== 'backlog' && (
                              <button
                                aria-label="Move left"
                                className="hover:text-(--beam-accent)"
                                onClick={e => {
                                  e.stopPropagation()
                                  handleMoveStatus(
                                    t.id,
                                    col.id === 'done' ? 'in_review' : col.id === 'in_review' ? 'in_progress' : 'backlog'
                                  )
                                }}
                              >
                                <Codicon name="arrow-left" size="12px" />
                              </button>
                            )}
                            {col.id !== 'done' && (
                              <button
                                aria-label="Move right"
                                className="hover:text-(--beam-accent)"
                                onClick={e => {
                                  e.stopPropagation()
                                  handleMoveStatus(
                                    t.id,
                                    col.id === 'backlog'
                                      ? 'in_progress'
                                      : col.id === 'in_progress'
                                        ? 'in_review'
                                        : 'done'
                                  )
                                }}
                              >
                                <Codicon name="arrow-right" size="12px" />
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )
            })}
          </div>
        ) : (
          <div className="divide-y divide-[rgba(242,237,228,0.06)] border border-[rgba(242,237,228,0.08)] rounded-[8px] bg-[var(--beam-surface-sidebar,#1d1b18)]">
            {filteredTasks.length === 0 ? (
              <div className="flex flex-col items-center justify-center p-8 text-(--beam-text-muted) text-xs">
                <Codicon className="mb-2 opacity-40 text-(--beam-accent)" name="checklist" size="28px" />
                <p>No work items found</p>
                <p className="text-[11px] opacity-70 mt-0.5">Type a new work item above and press Enter to add one.</p>
              </div>
            ) : (
              filteredTasks.map(t => (
                <div className="p-3 flex items-center justify-between hover:bg-[rgba(242,237,228,0.02)]" key={t.id}>
                  <div className="flex items-center gap-3">
                    <span className="font-mono text-xs text-(--beam-text-muted) w-16">{t.id}</span>
                    <span className="text-xs text-(--beam-text-primary) font-medium">{t.title}</span>
                    {t.project ? (
                      <span className="text-[11px] text-(--beam-accent) px-2 py-0.5 rounded bg-[rgba(255,176,32,0.1)]">
                        {t.project}
                      </span>
                    ) : null}
                  </div>
                  <div className="flex items-center gap-4 text-xs text-(--beam-text-muted)">
                    {t.assignee ? (
                      <span>{t.assignee}</span>
                    ) : (
                      <span className="text-(--beam-text-muted)/50 text-[11px]">Unassigned</span>
                    )}
                    {t.estimate ? <span className="font-mono">{t.estimate}</span> : null}
                    <span className="capitalize px-2 py-0.5 rounded bg-[rgba(242,237,228,0.05)]">
                      {t.status.replace('_', ' ')}
                    </span>
                  </div>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  )
}
