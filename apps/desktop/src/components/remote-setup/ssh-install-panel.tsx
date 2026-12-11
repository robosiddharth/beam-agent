import { useState } from 'react'

import { Button } from '@/components/ui/button'

export type SshInstallState = 'not_installed' | 'installing' | 'service_running' | 'needs_attention'

interface SshInstallPanelProps {
  connectionId: string
  status: SshInstallState
  progressMessage?: string
  error?: string
  linuxCommand: string
  windowsScript: string
  onInstall: () => void
  onRepair: () => void
}

export function SshInstallPanel({
  status,
  progressMessage,
  error,
  linuxCommand,
  windowsScript,
  onInstall,
  onRepair
}: SshInstallPanelProps) {
  const [showManual, setShowManual] = useState(false)
  const [manualOs, setManualOs] = useState<'unix' | 'windows'>('unix')
  const [copied, setCopied] = useState(false)

  const manualText = manualOs === 'windows' ? windowsScript : linuxCommand

  const copyManual = async () => {
    await navigator.clipboard.writeText(manualText)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  return (
    <div className="rounded-lg border border-border/60 bg-muted/30 p-3 text-xs space-y-2">
      <div className="flex items-center justify-between gap-2">
        <div>
          <div className="font-medium text-foreground">
            {status === 'service_running'
              ? 'Service running'
              : status === 'installing'
                ? 'Installing…'
                : status === 'needs_attention'
                  ? 'Needs attention'
                  : 'Not installed'}
          </div>
          {progressMessage ? <div className="text-muted-foreground">{progressMessage}</div> : null}
          {error ? <div className="text-destructive">{error}</div> : null}
        </div>
        <div className="flex items-center gap-2">
          {status === 'service_running' || status === 'needs_attention' ? (
            <Button disabled={status === 'installing'} onClick={onRepair} size="sm" variant="outline">
              Repair Beam
            </Button>
          ) : (
            <Button disabled={status === 'installing'} onClick={onInstall} size="sm">
              Install Beam
            </Button>
          )}
          <Button onClick={() => setShowManual(v => !v)} size="sm" variant="text">
            Install manually
          </Button>
        </div>
      </div>

      {showManual ? (
        <div className="space-y-2 border-t border-border/50 pt-2">
          <div className="flex items-center justify-between">
            <div className="flex gap-1">
              <Button
                onClick={() => setManualOs('unix')}
                size="sm"
                variant={manualOs === 'unix' ? 'secondary' : 'text'}
              >
                Linux / macOS
              </Button>
              <Button
                onClick={() => setManualOs('windows')}
                size="sm"
                variant={manualOs === 'windows' ? 'secondary' : 'text'}
              >
                Windows
              </Button>
            </div>
            <Button onClick={() => void copyManual()} size="sm" variant="outline">
              {copied ? 'Copied' : 'Copy'}
            </Button>
          </div>
          <pre className="max-h-48 overflow-auto rounded bg-background p-2 font-mono text-[11px]">{manualText}</pre>
          <p className="text-muted-foreground">
            Installs the private launcher under <code>.beam/bin/</code> and registers the gateway service without adding{' '}
            <code>beam</code> to PATH.
          </p>
        </div>
      ) : null}
    </div>
  )
}
