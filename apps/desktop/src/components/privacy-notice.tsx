/**
 * Central privacy notice — single source of truth for user-facing claims.
 *
 * Claims are limited to what source inspection in `docs/audit/data-flow.md`
 * proves. No retention, encryption-at-rest, or deletion guarantees are made.
 */

import { describeDestination } from './privacy-destination'

export interface PrivacyNoticeProps {
  providerLabel?: string
  destination?: string
  apiUrl?: string | null
  acknowledged: boolean
  onAcknowledge: () => void
}

export function PrivacyNotice({ providerLabel, destination, apiUrl, acknowledged, onAcknowledge }: PrivacyNoticeProps) {
  const who = providerLabel?.trim() || 'your selected provider'
  const where =
    apiUrl !== undefined
      ? describeDestination(apiUrl, providerLabel)
      : destination?.trim() || 'the endpoint you configured'

  return (
    <div
      className="grid gap-2 rounded-xl border border-(--beam-border-hairline) bg-(--ui-chat-bubble-background) p-4 text-sm"
      data-testid="privacy-notice"
    >
      <p className="font-medium">What leaves this device</p>
      <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
        <li>
          Your prompts, relevant chat history, and tool results (including file contents tools read) are sent to {who}{' '}
          for inference{where ? ` at ${where}` : ''}.
        </li>
        <li>
          Remote tools and integrations (web search, browser tools, MCP servers you enable) receive the inputs required
          for their operation.
        </li>
        <li>
          Marketplace discovery, downloads and updates contact external registries (ClawHub, skills.sh, LobeHub, GitHub)
          and the catalog index.
        </li>
        <li>
          Browser and computer-use integrations may interact with external websites and services you point them at.
        </li>
        <li>
          Local storage (sessions, memories, settings, credentials) lives in Beam's local home on this machine, but that
          does not mean inference or tool execution is local — model calls and remote tools run on their endpoints.
        </li>
      </ul>
      <p className="text-xs text-muted-foreground">
        We do not claim the external provider retains, deletes, or encrypts copies of your data, and we do not promise
        complete deletion on our side. If the destination above seems wrong, check your provider and endpoint settings
        before continuing.
      </p>
      {!acknowledged ? (
        <button className="justify-self-start text-xs font-medium underline" onClick={onAcknowledge} type="button">
          I understand {who} will receive what is needed for inference.
        </button>
      ) : null}
    </div>
  )
}
