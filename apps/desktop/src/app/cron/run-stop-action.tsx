import { PanelAction } from '../overlays/panel'

/** Job header Stop for a live run; not gated on `busy`, which this window's own Run-now holds. */
export function RunStopAction({
  onStop,
  runLive,
  stopping
}: {
  onStop: () => void
  runLive: boolean
  stopping: boolean
}) {
  if (!runLive && !stopping) {
    return null
  }

  return (
    <PanelAction disabled={stopping} icon={stopping ? 'loading' : 'debug-stop'} onClick={onStop} spinning={stopping}>
      {stopping ? 'Stopping…' : 'Stop'}
    </PanelAction>
  )
}

/** Why the newest attempt was stopped, under the job's metadata; hidden while a run is live. */
export function LastCancelledNote({ reason }: { reason: null | string }) {
  if (reason === null) {
    return null
  }

  return (
    <p className="text-[0.7rem] text-muted-foreground" data-slot="cron-last-cancelled">
      {reason ? `Last run stopped: ${reason}` : 'Last run stopped'}
    </p>
  )
}
