import { useStore } from '@nanostores/react'

import { Codicon } from '@/components/ui/codicon'

import { setTerminalTakeover } from '../store'

import { TerminalSlot } from './persistent'
import { TerminalRail } from './rail'
import { $terminals, createTerminal } from './terminals'

/** Pane-side terminal chrome: the body slot (which the persistent overlay chases)
 *  plus an explicit top header bar with close/add buttons, and the always-on tab rail. */
export function TerminalPaneChrome() {
  const terminals = useStore($terminals)

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-(--ui-terminal-surface-background)">
      {/* Explicit Terminal Header with Close and Add Actions */}
      <div className="flex h-8 shrink-0 items-center justify-between border-b border-[var(--beam-border-hairline,rgba(242,237,228,0.08))] bg-[var(--beam-surface-sidebar,#1d1b18)] px-3 text-xs text-(--beam-text-muted)">
        <div className="flex items-center gap-2">
          <Codicon className="text-(--beam-accent)" name="terminal" size="13px" />
          <span className="font-semibold text-(--beam-text-primary)">Terminal</span>
          {terminals.length > 0 && (
            <span className="font-mono text-[10px] text-(--beam-text-muted)">({terminals.length})</span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          <button
            aria-label="New Terminal"
            className="flex h-6 w-6 items-center justify-center rounded hover:bg-[rgba(242,237,228,0.08)] hover:text-(--beam-text-primary) transition-colors text-(--beam-text-muted)"
            onClick={() => createTerminal()}
            type="button"
          >
            <Codicon name="add" size="12px" />
          </button>
          <button
            aria-label="Close Terminal (hide panel)"
            className="flex h-6 w-6 items-center justify-center rounded hover:bg-[rgba(255,100,100,0.15)] hover:text-red-400 transition-colors text-(--beam-text-muted)"
            onClick={() => setTerminalTakeover(false)}
            type="button"
          >
            <Codicon name="close" size="13px" />
          </button>
        </div>
      </div>

      <div className="flex min-h-0 min-w-0 flex-1">
        <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          <TerminalSlot />
        </div>
        {terminals.length > 0 && <TerminalRail />}
      </div>
    </div>
  )
}
