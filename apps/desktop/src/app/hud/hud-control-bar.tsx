import { useStore } from '@nanostores/react'
import { useCallback, useEffect, useState } from 'react'

import { $busy } from '@/store/session'

interface VirtualPointerState {
  visible: boolean
  x: number
  y: number
  action: string
  button?: string
  behindOverlay?: boolean
  rippleTimestamp?: number
}

interface HudControlBarProps {
  onAskQuestion?: (question: string) => void
  onEmergencyStop?: () => void
}

export function HudControlBar({ onAskQuestion, onEmergencyStop }: HudControlBarProps) {
  const busy = useStore($busy)

  const [virtualPointer, setVirtualPointer] = useState<VirtualPointerState>({
    visible: false,
    x: 0,
    y: 0,
    action: 'idle'
  })

  // Listen to decoupled virtual AI mouse events
  useEffect(() => {
    const onVirtualMouse = window.beamDesktop?.hud?.onVirtualMouse

    if (!onVirtualMouse) {
      return
    }

    const unsubscribe = onVirtualMouse(event => {
      setVirtualPointer({
        visible: true,
        x: event.x,
        y: event.y,
        action: event.action,
        button: event.button,
        behindOverlay: Boolean(event.behind_overlay),
        rippleTimestamp: event.action.includes('click') ? Date.now() : undefined
      })

      // Auto-hide virtual pointer after 3 seconds of inactivity
      const timer = setTimeout(() => {
        setVirtualPointer(prev => ({ ...prev, visible: false }))
      }, 3000)

      return () => clearTimeout(timer)
    })

    return unsubscribe
  }, [])

  const handleStop = useCallback(() => {
    onEmergencyStop?.()

    try {
      void window.beamDesktop?.hud?.stopRun?.()
    } catch {
      // Best-effort IPC
    }
  }, [onEmergencyStop])

  return (
    <>
      {/* 1. Dedicated Top Companion Bar for Mid-Task Oversight */}
      <div
        className="pointer-events-auto flex items-center justify-between gap-3 px-3.5 py-1.5 rounded-lg border border-[#3a352e] bg-[#1d1b18]/90 backdrop-blur-md text-xs shadow-lg transition-[color,background-color,border-color,opacity] duration-(--beam-dur-panel) ease-(--beam-ease-enter) select-none"
        data-hud-control-bar
        style={{ margin: '0 0.5rem 0.35rem 0.5rem' }}
      >
        <div className="flex items-center gap-2">
          {busy ? (
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-[#ffb020] opacity-75" />
              <span className="relative inline-flex rounded-full h-2 w-2 bg-[#ffb020]" />
            </span>
          ) : (
            <span className="inline-flex rounded-full h-2 w-2 bg-[#8c8273]" />
          )}
          <span className="font-mono font-medium tracking-wide text-[#e6decb]">
            {busy ? 'BEAM COMPUTER USE ACTIVE' : 'BEAM GHOST HUD'}
          </span>
          {virtualPointer.behindOverlay && busy && (
            <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#ffb020]/20 text-[#ffb020] border border-[#ffb020]/40 font-mono">
              ACTING UNDER HUD
            </span>
          )}
        </div>

        {/* Quick Interaction Chips */}
        {busy && (
          <div className="flex items-center gap-1.5">
            <button
              className="px-2 py-0.5 rounded text-[11px] bg-[#272420] hover:bg-[#34302b] text-[#c4b9a3] hover:text-[#f3ede0] border border-[#3a352e] transition-colors cursor-pointer"
              onClick={() => onAskQuestion?.('What are you doing right now?')}
              aria-label="Ask Beam what it is currently executing"
              type="button"
            >
              What are you doing?
            </button>
            <button
              className="px-2 py-0.5 rounded text-[11px] bg-[#272420] hover:bg-[#34302b] text-[#c4b9a3] hover:text-[#f3ede0] border border-[#3a352e] transition-colors cursor-pointer"
              onClick={() => onAskQuestion?.('How much time will this task take?')}
              aria-label="Ask for estimated time remaining"
              type="button"
            >
              Time remaining?
            </button>
            <button
              className="flex items-center gap-1 px-2.5 py-0.5 rounded text-[11px] font-semibold bg-[#ef4444]/20 hover:bg-[#ef4444]/30 text-[#fca5a5] hover:text-[#ffffff] border border-[#ef4444]/50 transition-colors cursor-pointer"
              onClick={handleStop}
              aria-label="Halt current computer use task immediately"
              type="button"
            >
              <span className="inline-block h-1.5 w-1.5 rounded-sm bg-[#ef4444]" />
              STOP RUN
            </button>
          </div>
        )}
      </div>

      {/* 2. Decoupled Virtual AI Mouse Visual Pointer */}
      {virtualPointer.visible && (
        <div
          className="pointer-events-none fixed z-50 transition-transform duration-75 ease-out"
          style={{
            left: `${virtualPointer.x}px`,
            top: `${virtualPointer.y}px`,
            transform: 'translate(-2px, -2px)'
          }}
        >
          {/* Signal Amber Ghost Pointer SVG */}
          <svg className="h-6 w-6 drop-shadow-[0_2px_8px_rgba(255,176,32,0.6)]" viewBox="0 0 24 24">
            <path
              d="M3 3l7 18 3-7 7-3L3 3z"
              fill="#ffb020"
              stroke="#151412"
              strokeLinejoin="round"
              strokeWidth="1.5"
            />
          </svg>
          <div className="absolute left-4 top-4 flex items-center gap-1 px-1.5 py-0.5 rounded bg-[#1d1b18]/90 border border-[#ffb020]/60 text-[9px] font-mono font-bold text-[#ffb020] shadow-md whitespace-nowrap">
            <span>BEAM AI</span>
            {virtualPointer.behindOverlay && <span className="text-[8px] text-[#e6decb]">(SUB-LAYER)</span>}
          </div>

          {/* Click Ripple Effect */}
          {virtualPointer.rippleTimestamp && Date.now() - virtualPointer.rippleTimestamp < 500 && (
            <span
              className="absolute -left-3 -top-3 h-8 w-8 rounded-full border-2 border-[#ffb020] animate-ping opacity-75"
              key={virtualPointer.rippleTimestamp}
            />
          )}
        </div>
      )}
    </>
  )
}
