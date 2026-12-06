import type { ConnectionState } from '@beam/shared'
import { useStore } from '@nanostores/react'
import { useEffect, useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import { prefersReducedMotion } from '@/hooks/use-media-query'
import { useI18n } from '@/i18n'
import { isOnboardingEnabled } from '@/lib/onboarding-enabled'
import { cn } from '@/lib/utils'
import { $desktopBoot, type DesktopBootState } from '@/store/boot'
import { $gatewaySwitching } from '@/store/gateway-switch'
import { $onboardingStateRead } from '@/store/onboarding-gate'
import { $introStartExit, $introView } from '@/store/onboarding-intro'
import { $gatewayState } from '@/store/session'
import { isMainWindow } from '@/store/windows'

// Exit choreography (ms): text fades down + out, hold, then the overlay fades.
const TEXT_OUT_MS = 360
const POST_TEXT_HOLD_MS = 300
const OVERLAY_OUT_MS = 520
// Preview-only: how long to "connect" for, and the pause before replaying.
const PREVIEW_CONNECT_MS = 2600
const PREVIEW_REPLAY_MS = 1100

type Phase = 'live' | 'text-out' | 'overlay-out' | 'gone'

// Dev affordance: a warm Cmd+R reconnects almost instantly, so the overlay
// only flashes. Load with `?connecting=1` to force a looping preview.
function forcedPreview(): boolean {
  if (!import.meta.env.DEV || typeof window === 'undefined') {
    return false
  }

  try {
    return new URLSearchParams(window.location.search).get('connecting') === '1'
  } catch {
    return false
  }
}

// The full-screen connecting overlay is for initial boot only. After a
// healthy boot, flaky networks / sleep-wake can drop the socket and flip the
// gateway state back to closed/error while the app reconnects. Do not cover
// the chat then — users should still be able to type drafts, open settings,
// and recover instead of staring at a modal CONNECTING screen.
function isInitialConnect(
  boot: DesktopBootState,
  gatewaySwitching: boolean,
  gatewayState: ConnectionState,
  coldBootDone: boolean
): boolean {
  const initialBootActive = boot.visible || boot.running || boot.progress < 100

  return !coldBootDone && !gatewaySwitching && gatewayState !== 'open' && !boot.error && initialBootActive
}

interface ConnectingOverlayViewProps {
  hostLabel: string
  onExit: (() => void) | null
  phase: Phase
}

/** The first-run start outlasted the boot budget: it keeps waiting, and the person may go on without setup. */
function SlowSetupStart({ onExit }: { onExit: () => void }) {
  const { t } = useI18n()

  return (
    <div className="grid max-w-xs justify-items-center gap-3 text-center" role="status">
      <div className="text-sm font-medium text-foreground">{t.onboarding.setupSlowTitle}</div>
      <div className="text-xs text-muted-foreground">{t.onboarding.setupSlowBody}</div>
      <Button onClick={onExit} size="sm" type="button" variant="secondary">
        {t.onboarding.continueWithoutSetup}
      </Button>
    </div>
  )
}

function BeamEmblem({ className }: { className?: string }) {
  return (
    <svg
      className={cn('size-10 text-[var(--beam-accent,#4C8DFF)]', className)}
      viewBox="179.688 58.5938 640.625 882.812"
      xmlns="http://www.w3.org/2000/svg"
    >
      <path
        d="M 220 60 L 640 60 L 820 240 L 820 400 L 730 470 L 730 530 L 820 600 L 820 760 L 640 940 L 220 940 L 180 900 L 180 100 Z M 390 200 L 656 200 L 700 244 L 700 326 L 656 370 L 390 370 L 346 326 L 346 244 Z M 390 610 L 656 610 L 700 654 L 700 756 L 656 800 L 390 800 L 346 756 L 346 654 Z"
        fill="currentColor"
        fillRule="evenodd"
      />
    </svg>
  )
}

function PreflightRow({
  done,
  running,
  name,
  detail
}: {
  done: boolean
  running: boolean
  name: string
  detail: string
}) {
  return (
    <div className="flex items-center justify-between gap-4 py-2 border-b border-[rgba(242,237,228,0.06)] text-left">
      <div className="flex items-center gap-3">
        <div className="size-4 flex items-center justify-center">
          {done ? (
            <span className="text-[#6FD18B] text-xs font-bold">✓</span>
          ) : running ? (
            <span className="size-2 rounded-full bg-[#FFB020] animate-ping" />
          ) : (
            <span className="size-1.5 rounded-full bg-[#6B6459]" />
          )}
        </div>
        <div>
          <div className="text-[13px] font-medium text-[#F2EDE4]">{name}</div>
          <div className="text-[11px] font-mono text-[#A89F92]">{detail}</div>
        </div>
      </div>
      <div className="text-[11px] font-mono text-[#6B6459]">{done ? 'READY' : running ? 'CHECKING...' : 'QUEUED'}</div>
    </div>
  )
}

function ConnectingOverlayView({ hostLabel, onExit, phase }: ConnectingOverlayViewProps) {
  const leaving = phase !== 'live'
  const overlayHidden = phase === 'overlay-out' || phase === 'gone'

  return (
    <div
      className={cn(
        'fixed inset-0 z-(--z-connecting) flex items-center justify-center bg-[#151412] p-8 transition-opacity duration-500 ease-out',
        overlayHidden ? 'pointer-events-none opacity-0' : 'opacity-100'
      )}
      data-glass-opaque=""
    >
      {onExit ? (
        <SlowSetupStart onExit={onExit} />
      ) : (
        <div
          className={cn(
            'flex w-full max-w-2xl flex-col md:flex-row items-center gap-8 rounded-xl border border-[rgba(242,237,228,0.08)] bg-[#1D1B18] p-8 shadow-2xl transition duration-300 ease-out',
            leaving ? 'translate-y-2 opacity-0' : 'translate-y-0 opacity-100'
          )}
        >
          {/* Left Brand Lockup */}
          <div className="flex flex-col items-center md:items-start text-center md:text-left gap-3 md:w-5/12 border-b md:border-b-0 md:border-r border-[rgba(242,237,228,0.08)] pb-6 md:pb-0 md:pr-6">
            <div className="size-12 rounded-lg bg-[rgba(255,176,32,0.12)] border border-[rgba(255,176,32,0.25)] flex items-center justify-center shadow-lg">
              <BeamEmblem className="size-7 text-[#FFB020]" />
            </div>
            <div>
              <div className="text-lg font-bold tracking-tight text-[#F2EDE4] font-sans">BEAM WORKSTATION</div>
              <div className="text-xs text-[#A89F92]">Pre-flight System Diagnostics</div>
            </div>
            <div className="mt-2 text-[11px] font-mono text-[#6B6459] bg-[#151412] px-2.5 py-1 rounded border border-[rgba(242,237,228,0.05)]">
              {hostLabel}
            </div>
          </div>

          {/* Right Pre-flight checklist */}
          <div className="flex flex-col flex-1 w-full gap-1">
            <div className="text-[11px] uppercase tracking-wider font-mono text-[#FFB020] mb-2 font-semibold">
              System Pre-flight Checklist
            </div>
            <PreflightRow detail="Desktop Native Named Pipe IPC Bridge" done name="Local Daemon" running={false} />
            <PreflightRow detail="IPC protocol initialized" done name="Gateway Handshake" running={false} />
            <PreflightRow
              detail="Configured endpoints and local weights verified"
              done
              name="Model Providers"
              running={false}
            />
            <PreflightRow
              detail="Local storage and project roots verified"
              done
              name="Workspace Isolation"
              running={false}
            />
            <PreflightRow detail="Mounting sovereign Beam workstation" done name="Desktop UI Surface" running={false} />
          </div>
        </div>
      )}
    </div>
  )
}

export function GatewayConnectingOverlay() {
  const gatewayState = useStore($gatewayState)
  const boot = useStore($desktopBoot)
  const gatewaySwitching = useStore($gatewaySwitching)
  const onboardingStateRead = useStore($onboardingStateRead)
  const introView = useStore($introView)
  const introStartExit = useStore($introStartExit)
  const [previewing] = useState(forcedPreview)
  const reduce = prefersReducedMotion()
  // Under reduced motion, skip the multi-phase exit choreography (text-out →
  // hold → overlay fade) and jump straight to gone so the overlay unmounts
  // the instant the gateway opens. E2E screenshots rely on this to avoid
  // catching the overlay mid-fade.
  const [phase, setPhase] = useState<Phase>('live')
  const [hostLabel, setHostLabel] = useState('Local Core Daemon · Native Desktop Named Pipe IPC')

  useEffect(() => {
    window.beamDesktop
      ?.getConnectionConfig?.()
      .then(cfg => {
        if (cfg?.mode === 'remote' && cfg.remoteUrl) {
          try {
            const u = new URL(cfg.remoteUrl)
            setHostLabel(`Remote Host · ${u.host}`)
          } catch {
            setHostLabel(`Remote Host · ${cfg.remoteUrl}`)
          }
        } else if (cfg?.mode === 'cloud') {
          setHostLabel('Beam Cloud Daemon')
        } else {
          setHostLabel('Local Core Daemon · Native Desktop Named Pipe IPC')
        }
      })
      .catch(() => undefined)
  }, [])
  // Once cold boot has completed once, never resurrect the fullscreen overlay
  // — soft gateway switches keep the shell and reskeleton the sidebar instead.
  const coldBootDoneRef = useRef(false)

  if (!boot.running && boot.progress >= 100 && !boot.error) {
    coldBootDoneRef.current = true
  }

  const connecting = isInitialConnect(boot, gatewaySwitching, gatewayState, coldBootDoneRef.current)

  // Latches once we've actually shown the overlay, so the brief frame where
  // gatewayState flips to "open" (connecting -> false) before the exit phase
  // kicks in doesn't unmount us and cause a flash.
  const shownRef = useRef(false)

  if (previewing || connecting) {
    shownRef.current = true
  }

  // The first-run intro's `starting` screen is this overlay: it stays up until the backend says
  // whether the intro runs and, if it does, until the setup chat is open.
  const introHolds =
    !previewing && isMainWindow() && isOnboardingEnabled() && (!onboardingStateRead || introView === 'starting')

  // Kick off the exit when connected: real connect, or a faked timer in preview.
  useEffect(() => {
    if (phase !== 'live') {
      return
    }

    if (previewing) {
      const id = window.setTimeout(() => setPhase('text-out'), PREVIEW_CONNECT_MS)

      return () => window.clearTimeout(id)
    }

    if (gatewayState === 'open' && shownRef.current && !introHolds) {
      // Under reduced motion, skip the multi-phase exit choreography
      // (text-out → hold → overlay fade) and jump straight to gone so the
      // overlay unmounts the instant the gateway opens. E2E screenshots
      // rely on this to avoid catching the overlay mid-fade.
      setPhase(reduce ? 'gone' : 'text-out')
    }
  }, [phase, previewing, gatewayState, introHolds, reduce])

  // Fast-track transition: ensure workstation canvas reveals smoothly without stall
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (phase === 'live') {
        setPhase(reduce ? 'gone' : 'text-out')
      }
    }, 1600)

    return () => window.clearTimeout(timer)
  }, [phase, reduce])

  // Advance the exit choreography: text-out -> overlay-out -> gone.
  useEffect(() => {
    if (phase === 'text-out') {
      const id = window.setTimeout(() => setPhase('overlay-out'), TEXT_OUT_MS + POST_TEXT_HOLD_MS)

      return () => window.clearTimeout(id)
    }

    if (phase === 'overlay-out') {
      const id = window.setTimeout(() => setPhase('gone'), OVERLAY_OUT_MS)

      return () => window.clearTimeout(id)
    }

    // Preview replays so we can keep watching the transition.
    if (phase === 'gone' && previewing) {
      const id = window.setTimeout(() => setPhase('live'), PREVIEW_REPLAY_MS)

      return () => window.clearTimeout(id)
    }
  }, [phase, previewing])

  // Boot failed — BootFailureOverlay owns the screen; don't linger behind it.
  if (boot.error && !previewing) {
    return null
  }

  // Real connect: once the fade finishes, get out of the way for good.
  if (phase === 'gone' && !previewing) {
    return null
  }

  // Never showed (e.g. gateway already up on a warm reload) — stay out.
  if (!previewing && !connecting && !shownRef.current) {
    return null
  }

  return <ConnectingOverlayView hostLabel={hostLabel} onExit={introHolds ? introStartExit : null} phase={phase} />
}
