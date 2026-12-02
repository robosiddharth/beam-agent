import './siri-voice.css'

import { useStore } from '@nanostores/react'
import { type CSSProperties, useCallback, useEffect, useRef } from 'react'

import { Button } from '@/components/ui/button'
import { Tip } from '@/components/ui/tooltip'
import {
  AudioLines,
  ChevronDown,
  iconSize,
  Maximize,
  Mic,
  MicOff,
  StopFilled,
  Volume2,
  X,
  Zap
} from '@/lib/icons'
import { cn } from '@/lib/utils'
import {
  $voiceOverlayState,
  closeVoiceOverlay,
  toggleVoiceOverlayMinimized
} from '@/store/voice-overlay'

export function SiriVoiceOverlay() {
  const state = useStore($voiceOverlayState)
  const containerRef = useRef<HTMLDivElement>(null)

  // Sync real-time audio energy level as CSS custom property for 60fps GPU-accelerated styling
  useEffect(() => {
    if (containerRef.current) {
      containerRef.current.style.setProperty('--siri-audio-level', state.level.toFixed(3))
    }
  }, [state.level])

  const handleClose = useCallback(() => {
    if (state.onEnd) {
      state.onEnd()
    } else {
      closeVoiceOverlay()
    }
  }, [state])

  // Keyboard shortcut listener: Escape closes voice mode, Spacebar can toggle mute when focused
  useEffect(() => {
    if (!state.open) {return}

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        handleClose()
      }
    }

    window.addEventListener('keydown', handleKeyDown)

    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [handleClose, state.open])

  if (!state.open) {
    return null
  }

  // Minimized Compact Floating Mode (macOS Siri widget / iOS Dynamic Island pill style)
  if (state.minimized) {
    return (
      <aside
        aria-label="Beam Voice Agent Minimized"
        className="fixed bottom-6 right-6 z-9999 flex items-center gap-3 rounded-full border border-white/20 bg-slate-950/80 px-3.5 py-2 shadow-2xl backdrop-blur-xl transition-all duration-300 hover:border-white/40"
        ref={containerRef}
        style={{ '--siri-audio-level': state.level.toFixed(3) } as CSSProperties}
      >
        <button
          aria-label="Expand Voice Agent"
          className="relative flex size-9 items-center justify-center rounded-full bg-gradient-to-tr from-cyan-400 via-purple-500 to-pink-500 shadow-md transition-transform hover:scale-105 active:scale-95"
          onClick={toggleVoiceOverlayMinimized}
          type="button"
        >
          <div className="absolute inset-0 rounded-full animate-ping opacity-25 bg-purple-400" />
          <AudioLines className={cn(iconSize.sm, 'text-white')} />
        </button>

        <div className="flex flex-col text-left">
          <span className="text-xs font-semibold text-white tracking-wide flex items-center gap-1.5">
            <span className="size-1.5 rounded-full bg-cyan-400 animate-pulse" />
            {state.engineName}
          </span>
          <span className="text-[10px] text-slate-300 capitalize">
            {state.status === 'speaking' ? 'Speaking...' : state.status === 'listening' ? 'Listening...' : state.status}
          </span>
        </div>

        <div className="ml-2 flex items-center gap-1">
          <Tip label={state.muted ? 'Unmute' : 'Mute'} placement="control">
            <Button
              aria-label={state.muted ? 'Unmute' : 'Mute'}
              className="size-7 rounded-full text-slate-300 hover:text-white hover:bg-white/10"
              onClick={state.onToggleMute}
              size="icon"
              type="button"
              variant="ghost"
            >
              {state.muted ? <MicOff className={iconSize.xs} /> : <Mic className={iconSize.xs} />}
            </Button>
          </Tip>

          <Tip label="Expand" placement="control">
            <Button
              aria-label="Expand"
              className="size-7 rounded-full text-slate-300 hover:text-white hover:bg-white/10"
              onClick={toggleVoiceOverlayMinimized}
              size="icon"
              type="button"
              variant="ghost"
            >
              <Maximize className={iconSize.xs} />
            </Button>
          </Tip>

          <Tip label="Close Voice Mode" placement="control">
            <Button
              aria-label="Close Voice Mode"
              className="size-7 rounded-full text-slate-300 hover:text-rose-400 hover:bg-white/10"
              onClick={handleClose}
              size="icon"
              type="button"
              variant="ghost"
            >
              <X className={iconSize.xs} />
            </Button>
          </Tip>
        </div>
      </aside>
    )
  }

  // Full-Screen Immersive Modern Siri Experience (Apple Intelligence iridescent edge wave + glowing orb)
  return (
    <div
      aria-label="Beam Voice Agent Siri Experience"
      className="fixed inset-0 z-9990 flex flex-col items-center justify-between pointer-events-none select-none overflow-hidden"
      data-testid="siri-voice-overlay"
      ref={containerRef}
      style={{ '--siri-audio-level': state.level.toFixed(3) } as CSSProperties}
    >
      {/* 1. Screen-Edge Ambient Chromatic Border Wave (Apple Intelligence Glow) */}
      <div
        aria-hidden="true"
        className="siri-screen-edge-glow"
        data-active="true"
        data-status={state.status}
        data-testid="siri-screen-edge-glow"
      >
        <div className="siri-edge-border" />
        <div className="siri-edge-inner-glow" />
      </div>

      {/* Top Bar: Engine info, Latency, and Minimize / Close controls */}
      <header className="pointer-events-auto mt-8 flex w-full max-w-2xl items-center justify-between px-6 z-10">
        <div className="flex items-center gap-2.5 rounded-full border border-white/15 bg-black/40 px-3.5 py-1.5 backdrop-blur-xl shadow-lg">
          <Zap className={cn(iconSize.xs, 'text-cyan-400 animate-pulse')} />
          <span className="text-xs font-medium text-white/90 tracking-wide">{state.engineName}</span>
          <span className="text-[10px] text-cyan-300/80 font-mono px-1.5 py-0.5 rounded-full bg-cyan-950/60 border border-cyan-500/20">
            &lt;1GB ONNX
          </span>
        </div>

        <div className="flex items-center gap-1.5 rounded-full border border-white/15 bg-black/40 p-1 backdrop-blur-xl shadow-lg">
          <Tip label="Minimize to widget" placement="control">
            <Button
              aria-label="Minimize"
              className="size-7 rounded-full text-white/70 hover:text-white hover:bg-white/15"
              onClick={toggleVoiceOverlayMinimized}
              size="icon"
              type="button"
              variant="ghost"
            >
              <ChevronDown className={iconSize.xs} />
            </Button>
          </Tip>

          <Tip label="Close Voice Mode (Esc)" placement="control">
            <Button
              aria-label="Close Voice Mode"
              className="size-7 rounded-full text-white/70 hover:text-rose-400 hover:bg-rose-500/20"
              onClick={handleClose}
              size="icon"
              type="button"
              variant="ghost"
            >
              <X className={iconSize.xs} />
            </Button>
          </Tip>
        </div>
      </header>

      {/* 2. Center Stage: Fluid Morphing Glowing Voice Orb */}
      <main className="pointer-events-auto flex flex-1 flex-col items-center justify-center my-auto z-10">
        <div
          aria-label={`Voice Orb: ${state.status}`}
          className="siri-orb-container group"
          data-status={state.status}
          data-testid="siri-voice-orb"
          onClick={state.status === 'speaking' ? state.onInterrupt : state.onToggleMute}
          onKeyDown={e => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault()

              if (state.status === 'speaking') {state.onInterrupt?.()}
              else {state.onToggleMute?.()}
            }
          }}
          role="button"
          tabIndex={0}
        >
          {/* Audio reactive ambient aura */}
          <div className="siri-orb-backdrop" />

          {/* Chromatic outer spinning ring */}
          <div className="siri-orb-outer-ring" />

          {/* Harmonic acoustic sound-wave ripple rings (active during speaking) */}
          <div className="siri-acoustic-ring siri-acoustic-ring-1" />
          <div className="siri-acoustic-ring siri-acoustic-ring-2" />
          <div className="siri-acoustic-ring siri-acoustic-ring-3" />

          {/* Morphing fluid middle layer */}
          <div className="siri-orb-middle-layer" />

          {/* Core glass sphere with specular highlight */}
          <div className="siri-orb-core">
            <div className="siri-orb-specular-highlight" />
            {state.status === 'speaking' ? (
              <Volume2 className={cn(iconSize.lg, 'text-white drop-shadow-md animate-pulse')} />
            ) : state.muted ? (
              <MicOff className={cn(iconSize.lg, 'text-white/60 drop-shadow-md')} />
            ) : (
              <Mic className={cn(iconSize.lg, 'text-white drop-shadow-md')} />
            )}
          </div>
        </div>

        {/* State Status Indicator Pill */}
        <div className="mt-8 flex items-center gap-2 rounded-full border border-white/10 bg-black/50 px-4 py-1.5 backdrop-blur-xl shadow-xl">
          <span
            className={cn(
              'size-2 rounded-full',
              state.status === 'listening'
                ? 'bg-emerald-400 animate-pulse'
                : state.status === 'thinking'
                  ? 'bg-amber-400 animate-ping'
                  : state.status === 'speaking'
                    ? 'bg-cyan-400 animate-pulse'
                    : state.status === 'interrupted'
                      ? 'bg-rose-400'
                      : 'bg-white/40'
            )}
          />
          <span className="text-xs font-medium tracking-wider uppercase text-white/80">
            {state.status === 'listening' && (state.muted ? 'Muted' : 'Listening...')}
            {state.status === 'transcribing' && 'Transcribing...'}
            {state.status === 'thinking' && 'Thinking...'}
            {state.status === 'speaking' && 'Speaking...'}
            {state.status === 'interrupted' && 'Interrupted'}
            {state.status === 'idle' && 'Ready'}
          </span>
        </div>
      </main>

      {/* 3. Live Streaming Transcript HUD & Tactile Action Bar */}
      <footer className="pointer-events-auto mb-10 flex w-full max-w-xl flex-col items-center gap-5 px-6 z-10">
        {/* Dynamic Transcript Stream Bubble */}
        {(state.userTranscript || state.assistantTranscript) && (
          <div
            className="siri-glass-card w-full rounded-2xl p-5 text-center transition-all duration-300 animate-in fade-in slide-in-from-bottom-3"
            data-testid="siri-transcript-stream"
          >
            {state.userTranscript && (
              <div className="mb-2">
                <span className="text-[11px] font-semibold tracking-wider uppercase text-cyan-400 block mb-0.5">
                  You
                </span>
                <p className="text-base font-normal text-white/95 leading-relaxed">
                  "{state.userTranscript}"
                </p>
              </div>
            )}

            {state.assistantTranscript && (
              <div className={cn(state.userTranscript && 'mt-3 pt-3 border-t border-white/10')}>
                <span className="text-[11px] font-semibold tracking-wider uppercase text-purple-400 block mb-0.5">
                  Beam
                </span>
                <p className="text-sm font-light text-white/85 leading-relaxed">
                  {state.assistantTranscript}
                </p>
              </div>
            )}
          </div>
        )}

        {/* Tactile Control Buttons Bar */}
        <div className="flex items-center gap-3 rounded-full border border-white/20 bg-black/60 p-1.5 shadow-2xl backdrop-blur-2xl">
          {/* Mic Mute / Unmute */}
          <Tip label={state.muted ? 'Unmute Mic' : 'Mute Mic'} placement="control">
            <Button
              aria-label={state.muted ? 'Unmute Mic' : 'Mute Mic'}
              aria-pressed={state.muted}
              className={cn(
                'size-11 rounded-full text-white transition-all',
                state.muted
                  ? 'bg-rose-500/20 text-rose-300 hover:bg-rose-500/30 border border-rose-500/40'
                  : 'bg-white/10 hover:bg-white/20'
              )}
              onClick={state.onToggleMute}
              size="icon"
              type="button"
            >
              {state.muted ? <MicOff className={iconSize.md} /> : <Mic className={iconSize.md} />}
            </Button>
          </Tip>

          {/* Interrupt / Barge-In Button (sub-60ms cancel) */}
          {state.status === 'speaking' && (
            <Tip label="Interrupt Playback (Barge-In)" placement="control">
              <Button
                aria-label="Interrupt Playback"
                className="h-11 rounded-full bg-rose-600/80 hover:bg-rose-600 text-white px-5 gap-2 font-medium text-xs shadow-lg animate-in zoom-in-95 duration-150"
                onClick={state.onInterrupt}
                type="button"
              >
                <StopFilled className={iconSize.sm} />
                <span>Interrupt</span>
              </Button>
            </Tip>
          )}

          {/* End Conversation */}
          <Tip label="End Conversation" placement="control">
            <Button
              aria-label="End Conversation"
              className="h-11 rounded-full bg-white/15 hover:bg-rose-500/80 hover:text-white text-white/90 px-6 font-medium text-xs transition-colors"
              onClick={handleClose}
              type="button"
            >
              <span>Done</span>
            </Button>
          </Tip>
        </div>
      </footer>
    </div>
  )
}
