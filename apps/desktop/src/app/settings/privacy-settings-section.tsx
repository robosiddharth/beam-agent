import { PrivacyNotice } from '@/components/privacy-notice'
import { readAllPrivacyAcknowledgements } from '@/store/privacy-acknowledgement'

const TOOL_CLASSIFICATIONS: ReadonlyArray<{ name: string; kind: string; destination: string }> = [
  { name: 'web_search', kind: 'REMOTE', destination: 'the search endpoint you configured' },
  { name: 'web_extract', kind: 'REMOTE', destination: 'the target URL host' },
  { name: 'browser_*', kind: 'MIXED', destination: 'external websites and services you select' },
  { name: 'computer_use_*', kind: 'MIXED', destination: 'external apps/websites you select' },
  { name: 'mcp_* (stdio)', kind: 'LOCAL', destination: '' },
  { name: 'mcp_* (http/sse)', kind: 'REMOTE', destination: 'the MCP server endpoint you configured' },
  { name: 'terminal (local)', kind: 'LOCAL', destination: '' },
  { name: 'terminal (docker/ssh/cloud)', kind: 'MIXED', destination: 'the sandbox/cloud host you configured' },
]

export function PrivacySettingsSection() {
  const acks = readAllPrivacyAcknowledgements()
  const acknowledged = Object.keys(acks).length > 0

  return (
    <section aria-label="Privacy" className="grid gap-3">
      <PrivacyNotice acknowledged={acknowledged} onAcknowledge={() => {}} providerLabel="your selected provider" />
      <div className="grid gap-2">
        <p className="text-sm font-medium">Remote and mixed integrations</p>
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          {TOOL_CLASSIFICATIONS.map(row => (
            <li key={row.name}>
              {row.name}: {row.kind}
              {row.destination ? ` — ${row.destination}` : ''}
            </li>
          ))}
          <li>UNKNOWN: destinations that cannot be determined reliably are labelled as such (never assumed local).</li>
        </ul>
      </div>
    </section>
  )
}
