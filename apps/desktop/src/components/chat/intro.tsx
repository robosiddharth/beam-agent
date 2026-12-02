import { useStore } from '@nanostores/react'
import { useState } from 'react'
import { useInRouterContext, useNavigate } from 'react-router'

import { requestComposerFocus, requestComposerInsert } from '@/app/chat/composer/focus'
import { CAPABILITIES_ROUTE } from '@/app/routes'
import { Codicon } from '@/components/ui/codicon'
import { useI18n } from '@/i18n'
import { capitalize, normalize } from '@/lib/text'
import { cn } from '@/lib/utils'
import { openProjectCreate } from '@/store/projects'
import { $sessions } from '@/store/session'

import introCopyJsonl from './intro-copy.jsonl?raw'

type IntroCopy = {
  headline: string
  body: string
}

type IntroCopyRecord = IntroCopy & {
  personality: string
}

export type IntroProps = {
  personality?: string
  seed?: number
}

const NEUTRAL_PERSONALITIES = new Set(['', 'default', 'none', 'neutral'])

const FALLBACK_COPY: IntroCopy[] = [
  {
    headline: 'What are we moving today?',
    body: "Send a bug, branch, plan, or rough idea. I'll inspect the repo and turn it into the next concrete step."
  },
  {
    headline: "What's on your mind?",
    body: "Bring the code, question, or stuck part. I'll read the room before making changes."
  },
  {
    headline: 'What should Beam look at?',
    body: "Send the task, failing path, or half-formed plan. I'll help turn it into action."
  },
  {
    headline: 'Where should we start?',
    body: "Bring the problem, goal, or file. I'll inspect first and keep the next step concrete."
  },
  {
    headline: 'What needs attention?',
    body: "Send the context you have. I'll help sort it into a plan or a fix."
  }
]

function normalizeKey(value?: string): string {
  return normalize(value)
}

function titleize(value: string): string {
  return value
    .split(/[-_\s]+/)
    .filter(Boolean)
    .map(capitalize)
    .join(' ')
}

function isIntroCopyRecord(value: unknown): value is IntroCopyRecord {
  if (!value || typeof value !== 'object') {
    return false
  }

  const record = value as Record<string, unknown>

  return (
    typeof record.personality === 'string' &&
    typeof record.headline === 'string' &&
    typeof record.body === 'string' &&
    Boolean(record.personality.trim()) &&
    Boolean(record.headline.trim()) &&
    Boolean(record.body.trim())
  )
}

function parseIntroCopy(raw: string): Record<string, IntroCopy[]> {
  const byPersonality: Record<string, IntroCopy[]> = {}

  for (const line of raw.split(/\r?\n/)) {
    const trimmed = line.trim()

    if (!trimmed) {
      continue
    }

    try {
      const parsed: unknown = JSON.parse(trimmed)

      if (!isIntroCopyRecord(parsed)) {
        continue
      }

      const key = normalizeKey(parsed.personality)
      byPersonality[key] ??= []
      byPersonality[key].push({
        headline: parsed.headline.trim(),
        body: parsed.body.trim()
      })
    } catch {
      // Bad generated copy should not break the whole desktop app.
    }
  }

  return byPersonality
}

const INTRO_COPY_BY_PERSONALITY = parseIntroCopy(introCopyJsonl)

function neutralCopy(): IntroCopy[] {
  return INTRO_COPY_BY_PERSONALITY.none || INTRO_COPY_BY_PERSONALITY.default || FALLBACK_COPY
}

function fallbackCopyForPersonality(personalityKey: string): IntroCopy[] {
  if (NEUTRAL_PERSONALITIES.has(personalityKey)) {
    return neutralCopy()
  }

  const label = titleize(personalityKey)

  return [
    {
      headline: `${label} mode is on. What should we work on?`,
      body: "Send the task, file, or rough idea. I'll use your configured voice and keep the work grounded in this repo."
    },
    {
      headline: `What does ${label} Beam need to see?`,
      body: "Bring the context or the stuck part. I'll adapt to your configured personality."
    },
    {
      headline: `${label} mode is ready.`,
      body: "Send the problem, file, or idea. I'll follow the personality you've configured."
    },
    {
      headline: `What should ${label} Beam tackle?`,
      body: "Drop the task here. I'll keep the work grounded in the repo."
    },
    {
      headline: 'Where should we begin?',
      body: `Give me the context and I'll answer in ${label} mode.`
    }
  ]
}

function pickCopy(copies: IntroCopy[], seed = 0): IntroCopy {
  return copies[Math.abs(seed) % copies.length] || FALLBACK_COPY[0]
}

function resolveCopy(personality?: string, seed?: number): IntroCopy {
  const personalityKey = normalizeKey(personality)

  const copies = NEUTRAL_PERSONALITIES.has(personalityKey)
    ? INTRO_COPY_BY_PERSONALITY[personalityKey] || neutralCopy()
    : INTRO_COPY_BY_PERSONALITY[personalityKey] || fallbackCopyForPersonality(personalityKey)

  return pickCopy(copies, seed)
}

interface QuickActionPillProps {
  icon: string
  label: string
  onClick: () => void
}

function QuickActionPill({ icon, label, onClick }: QuickActionPillProps) {
  return (
    <button
      className={cn(
        'beam-transition inline-flex h-8 cursor-pointer items-center gap-2 rounded-[4px]',
        'border border-[var(--beam-border-hairline,rgba(242,237,228,0.10))] bg-[var(--beam-surface-elevated,#27241f)] px-3.5',
        'text-[12.5px] font-medium text-[var(--beam-text-secondary,#a89f92)]',
        'hover:border-[var(--beam-accent,#ffb020)] hover:bg-[rgba(255,176,32,0.08)] hover:text-[var(--beam-text-primary,#f2ede4)]'
      )}
      onClick={onClick}
      type="button"
    >
      <Codicon className="text-[13px]" name={icon} />
      <span>{label}</span>
    </button>
  )
}

function ExploreCapabilitiesPill({ label }: { label: string }) {
  const navigate = useNavigate()

  return <QuickActionPill icon="zap" label={label} onClick={() => navigate(CAPABILITIES_ROUTE)} />
}

export function Intro({ personality, seed }: IntroProps) {
  const { t } = useI18n()
  // Dynamic, friendly copy — never a hardcoded username. The headline is the
  // sovereign greeting; the body rotates from the personality copy bank
  // (localized stock when the locale provides it, else the JSONL bank).
  const personalityKey = normalizeKey(personality)
  const stock = t.intro?.stock?.[personalityKey]
  const custom = !NEUTRAL_PERSONALITIES.has(personalityKey) ? t.intro?.custom?.(titleize(personalityKey)) : undefined
  const copy = stock?.length
    ? { headline: 'What can we get done today?', body: stock[Math.abs(seed ?? 0) % stock.length] }
    : custom?.length
      ? { headline: 'What can we get done today?', body: custom[Math.abs(seed ?? 0) % custom.length] }
      : { headline: 'What can we get done today?', body: resolveCopy(personality, seed).body }
  return (
    <div
      className="pointer-events-auto flex w-full max-w-[840px] min-w-0 flex-col items-center justify-center px-4 pt-20 pb-36 text-center text-foreground mx-auto"
      data-slot="aui_intro"
    >
      {/* Ambient Stylized Watermark Emblem */}
      <div className="mb-8 flex size-14 items-center justify-center rounded-2xl bg-[rgba(255,176,32,0.08)] border border-[rgba(255,176,32,0.18)] shadow-[0_0_40px_rgba(255,176,32,0.12)]">
        <svg
          className="size-8 text-(--beam-accent)"
          viewBox="179.688 58.5938 640.625 882.812"
          xmlns="http://www.w3.org/2000/svg"
        >
          <path
            d="M 220 60 L 640 60 L 820 240 L 820 400 L 730 470 L 730 530 L 820 600 L 820 760 L 640 940 L 220 940 L 180 900 L 180 100 Z M 390 200 L 656 200 L 700 244 L 700 326 L 656 370 L 390 370 L 346 326 L 346 244 Z M 390 610 L 656 610 L 700 654 L 700 756 L 656 800 L 390 800 L 346 756 L 346 654 Z"
            fill="currentColor"
            fillRule="evenodd"
          />
        </svg>
      </div>

      {/* Hero Greeting — dynamic, no username */}
      <h1 className="text-3xl md:text-4xl font-normal tracking-tight text-[var(--beam-text-primary,#f2ede4)] font-sans mb-3 select-none">
        What can we get done today?
      </h1>
      <p className="max-w-[480px] text-sm leading-relaxed text-[var(--beam-text-secondary,#a89f92)] select-none">
        {copy.body}
      </p>
    </div>
  )
}
