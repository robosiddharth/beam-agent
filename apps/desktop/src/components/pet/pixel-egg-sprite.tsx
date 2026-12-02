import { type CSSProperties, useEffect, useRef } from 'react'

/**
 * Animated egg — the pet-generate preview and the hatch dialog.
 *
 * The shell is drawn from vector geometry on a canvas (no sprite sheet): frames
 * 0–5 are the intact squash/stretch bounce, 6–11 grow a jagged crack and then
 * open. `mode="bounce"` loops 0–5 (never shows a crack); `mode="hatch"` plays
 * 6–11 once then calls onDone. The export name is kept for its four callers even
 * though the art is no longer pixel art.
 */

const TOTAL_FRAMES = 12
const BOUNCE_FRAMES = 6 // 0..5 — intact egg only; cracks start at frame 6
const HATCH_START = 6 // first crack frame
// Per-frame speed *while* a bounce is playing.
const BOUNCE_MS = 250
const HATCH_MS = 190
// Harvest-Moon idle: the egg rests on frame 0 for a long, randomized gap between
// bounces so it reads as "occasionally stirs", not "constantly animating".
const REST_MIN_MS = 2600
const REST_MAX_MS = 6200

// Shell palette: warm creme body, dark warm outline.
const SHELL_TOP = '#FDF9EE'
const SHELL_MID = '#E4D3B4'
const SHELL_BOTTOM = '#C9B491'
const SHELL_OUTLINE = '#4E423A'
const CRACK_INK = '#3A3029'

interface Pose {
  /** Offset as a fraction of the art box. */
  dy: number
  /** Squash/stretch about the egg's centre. */
  sx: number
  sy: number
}

// frame → pose. 0–5 bounce (rest, crouch, launch, peak, fall, land); the hatch
// frames keep the rest pose while the crack grows.
const POSES: ReadonlyArray<Pose> = [
  { dy: 0, sx: 1, sy: 1 },
  { dy: 0.03, sx: 1.06, sy: 0.92 },
  { dy: -0.05, sx: 0.96, sy: 1.06 },
  { dy: -0.08, sx: 0.98, sy: 1.03 },
  { dy: -0.04, sx: 1, sy: 1 },
  { dy: 0.02, sx: 1.08, sy: 0.9 }
]

const REST_POSE: Pose = { dy: 0, sx: 1, sy: 1 }

const CX = 50
const CY = 54
const RX = 30
const RY = 36

/** The crack runs across the shell just above its waist. */
const CRACK: ReadonlyArray<readonly [number, number]> = [
  [CX - RX * 0.9, 44],
  [CX - RX * 0.55, 38],
  [CX - RX * 0.25, 45],
  [CX + RX * 0.05, 37],
  [CX + RX * 0.35, 45],
  [CX + RX * 0.6, 38],
  [CX + RX * 0.9, 44]
]

function shellPath(ctx: CanvasRenderingContext2D) {
  ctx.beginPath()
  ctx.moveTo(CX, CY - RY)
  ctx.bezierCurveTo(CX + RX * 0.78, CY - RY, CX + RX, CY + RY * 0.1, CX + RX, CY + RY * 0.35)
  ctx.bezierCurveTo(CX + RX, CY + RY * 0.78, CX + RX * 0.56, CY + RY, CX, CY + RY)
  ctx.bezierCurveTo(CX - RX * 0.56, CY + RY, CX - RX, CY + RY * 0.78, CX - RX, CY + RY * 0.35)
  ctx.bezierCurveTo(CX - RX, CY + RY * 0.1, CX - RX * 0.78, CY - RY, CX, CY - RY)
  ctx.closePath()
}

/** The crack's vertices up to `progress` (0..1), interpolating the last segment. */
function crackPoints(progress: number): Array<readonly [number, number]> {
  const segments = CRACK.length - 1
  const reached = progress * segments
  const whole = Math.min(Math.floor(reached), segments)
  const points: Array<readonly [number, number]> = [CRACK[0]]

  for (let index = 1; index <= whole; index++) {
    points.push(CRACK[index])
  }

  const partial = reached - whole

  if (partial > 0 && whole + 1 < CRACK.length) {
    const [ax, ay] = CRACK[whole]
    const [bx, by] = CRACK[whole + 1]
    points.push([ax + (bx - ax) * partial, ay + (by - ay) * partial])
  }

  return points
}

/** Trace the crack up to `progress` (0..1), optionally closing it into a gap. */
function crackPath(ctx: CanvasRenderingContext2D, progress: number, open: boolean) {
  const points = crackPoints(progress)

  ctx.beginPath()
  ctx.moveTo(points[0][0], points[0][1])

  for (let index = 1; index < points.length; index++) {
    ctx.lineTo(points[index][0], points[index][1])
  }

  if (!open) {
    return
  }

  // Walk back along a lifted copy of the crack to close the gap (the lid line).
  const lift = 5

  for (let index = points.length - 1; index >= 0; index--) {
    ctx.lineTo(points[index][0], points[index][1] - lift)
  }

  ctx.closePath()
}

function drawEgg(ctx: CanvasRenderingContext2D, dim: number, frame: number) {
  ctx.clearRect(0, 0, dim, dim)

  const scale = dim / 100
  const pose = frame < BOUNCE_FRAMES ? POSES[frame] : REST_POSE
  const hatching = frame >= HATCH_START
  const progress = hatching ? (frame - HATCH_START) / (TOTAL_FRAMES - 1 - HATCH_START) : 0

  ctx.save()
  ctx.translate((CX + pose.dy * 0) * scale, (CY + pose.dy * 100) * scale)
  ctx.scale(pose.sx * scale, pose.sy * scale)
  ctx.translate(-CX, -CY)

  const shell = ctx.createLinearGradient(0, CY - RY, 0, CY + RY)
  shell.addColorStop(0, SHELL_TOP)
  shell.addColorStop(0.62, SHELL_MID)
  shell.addColorStop(1, SHELL_BOTTOM)

  shellPath(ctx)
  ctx.fillStyle = shell
  ctx.fill()
  ctx.lineWidth = 2.4
  ctx.strokeStyle = SHELL_OUTLINE
  ctx.stroke()

  if (hatching) {
    ctx.lineWidth = 2.2
    ctx.strokeStyle = CRACK_INK
    crackPath(ctx, progress, false)
    ctx.stroke()

    if (frame >= TOTAL_FRAMES - 1) {
      crackPath(ctx, 1, true)
      ctx.fillStyle = CRACK_INK
      ctx.fill()
    }
  }

  ctx.restore()
}

interface PixelEggSpriteProps {
  mode: 'bounce' | 'hatch'
  /** On-screen size (px, square). */
  size: number
  /**
   * Slot position in a grid of eggs. Used to deterministically spread each egg's
   * first bounce across the rest window so neighbours never stir together (random
   * jitter alone can collide with only a handful of eggs).
   */
  index?: number
  className?: string
  style?: CSSProperties
  /** Fired once when a `hatch` run reaches the final frame. */
  onDone?: () => void
}

export function PixelEggSprite({ mode, size, index = 0, className, style, onDone }: PixelEggSpriteProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const onDoneRef = useRef(onDone)
  onDoneRef.current = onDone

  useEffect(() => {
    const canvas = canvasRef.current
    const ctx = canvas?.getContext('2d')

    if (!canvas || !ctx) {
      return
    }

    const dpr = Math.min(window.devicePixelRatio || 1, 3)
    const dim = Math.round(size * dpr)
    canvas.width = dim
    canvas.height = dim

    const lastFrame = TOTAL_FRAMES - 1
    // Mild per-egg speed jitter so bounces don't feel mechanical.
    const frameMs = (mode === 'bounce' ? BOUNCE_MS : HATCH_MS) * (0.85 + Math.random() * 0.3)
    const restMs = () => REST_MIN_MS + Math.random() * (REST_MAX_MS - REST_MIN_MS)
    // First bounce: a deterministic per-slot slice of the rest window (so two
    // eggs never start together) plus a little random jitter on top.
    const firstDelay = ((index % 4) + 1) * (REST_MIN_MS / 4) + Math.random() * REST_MIN_MS

    const render = (frame: number) => {
      drawEgg(ctx, dim, frame)
    }

    let raf: number | null = null
    let wakeTimer: number | null = null
    let stopped = false
    let step = 0
    let finished = false
    // bounce: `nextAt` is when the next thing happens — the next bounce frame, or
    // the start of a new bounce after a rest. hatch: `lastHatch` time-gates frames.
    let resting = mode === 'bounce'
    let nextAt = 0
    let lastHatch = 0
    let hatchStarted = false

    const cancelWakeTimer = () => {
      if (wakeTimer !== null) {
        window.clearTimeout(wakeTimer)
        wakeTimer = null
      }
    }

    const cancelRaf = () => {
      if (raf !== null) {
        window.cancelAnimationFrame(raf)
        raf = null
      }
    }

    let scheduleFrame: (delayMs?: number) => void

    const tick = (now: number) => {
      raf = null

      if (stopped) {
        return
      }

      if (mode === 'hatch') {
        if (!hatchStarted) {
          hatchStarted = true
          lastHatch = now
          step = HATCH_START
          render(step)
          scheduleFrame(frameMs)

          return
        }

        const remaining = frameMs - (now - lastHatch)

        if (remaining > 0) {
          scheduleFrame(remaining)

          return
        }

        lastHatch = now
        step = Math.min(step + 1, lastFrame)
        render(step)

        if (step >= lastFrame) {
          if (!finished) {
            finished = true
            onDoneRef.current?.()
          }

          return // hold the cracked-open last frame without further work
        }

        scheduleFrame(frameMs)

        return
      }

      // bounce: rest on frame 0, play 0..5, then rest again.
      if (!nextAt) {
        render(0)
        nextAt = now + firstDelay // staggered first bounce, per slot
        scheduleFrame(firstDelay)

        return
      }

      if (now < nextAt) {
        scheduleFrame(nextAt - now)

        return
      }

      if (resting) {
        resting = false
        step = 0
        render(0)
        nextAt = now + frameMs
        scheduleFrame(frameMs)

        return
      }

      step += 1

      if (step >= BOUNCE_FRAMES) {
        resting = true
        render(0)
        const delay = restMs()
        nextAt = now + delay
        scheduleFrame(delay)

        return
      }

      render(step)
      nextAt = now + frameMs
      scheduleFrame(frameMs)
    }

    scheduleFrame = (delayMs = 0) => {
      if (stopped || raf !== null || wakeTimer !== null) {
        return
      }

      if (delayMs > 16) {
        wakeTimer = window.setTimeout(() => {
          wakeTimer = null
          scheduleFrame()
        }, delayMs)

        return
      }

      raf = window.requestAnimationFrame(tick)
    }

    scheduleFrame()

    return () => {
      stopped = true
      cancelWakeTimer()
      cancelRaf()
    }
  }, [mode, size, index])

  return <canvas className={className} ref={canvasRef} style={{ width: size, height: size, ...style }} />
}
