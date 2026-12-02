import { cn } from '@/lib/utils'

// Shared class names for the composer's control row, in a module of their own
// so both the row (`controls.tsx`) and the menus it renders can wear them
// without importing each other in a cycle.

export const ICON_BTN = 'size-7 shrink-0 rounded-[6px]'

export const GHOST_ICON_BTN = cn(
  ICON_BTN,
  'text-[var(--beam-text-secondary,#8E96A8)] hover:bg-[rgba(255,255,255,0.06)] hover:text-[var(--beam-text-primary,#E2E6EE)] beam-transition'
)

// Primary Send button: circular 30x30px button.
// Idle / Empty: background rgba(255, 255, 255, 0.08), arrow icon in var(--beam-text-muted, #5C6475).
// Active: solid sapphire blue var(--beam-accent, #4C8DFF), white arrow, hover lift via .beam-transition.
export const PRIMARY_ICON_BTN = cn(
  'size-[30px] shrink-0 rounded-full p-0 flex items-center justify-center transition-[color,background-color,box-shadow,opacity] duration-(--beam-dur-control) ease-(--beam-ease-enter)',
  'bg-[#3b82f6] text-white hover:bg-[#2563eb] hover:shadow-[0_0_12px_rgba(59,130,246,0.4)]',
  'disabled:bg-[rgba(255,255,255,0.08)] disabled:text-[var(--beam-text-muted,#5C6475)] disabled:opacity-80 disabled:shadow-none'
)

/** A toggle that is currently ON — dictation, spoken replies, the wake word. */
export const ACTIVE_ICON_BTN = 'bg-primary/10 text-primary hover:bg-primary/15 hover:text-primary'
