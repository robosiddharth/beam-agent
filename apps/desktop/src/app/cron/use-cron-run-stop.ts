import { useStore } from '@nanostores/react'
import { useCallback, useEffect, useRef, useState } from 'react'

import { cancelCronJobRun, type CronJob } from '@/beam'
import { getCronJobsSnapshotScope } from '@/store/cron'
import { $cronChangeTick } from '@/store/live-sync'
import { notify, notifyError } from '@/store/notifications'

import { cronRequestScope, mutateAndRefreshCronJobs, refreshCronJobs } from './cron-actions'
import { jobTitle, truncateText } from './job-state'
import { stopOutcome } from './run-control'

const LIVE_RUN_POLL_MS = 1500

interface CronRunStopOptions {
  jobs: CronJob[]
  profile: string
  watch: boolean
}

export interface CronRunStop {
  stop: (job: CronJob) => Promise<void>
  stoppingJobIds: ReadonlySet<string>
}

interface PendingStop {
  executionId: string
  scope: string
  title: string
}

export function useCronRunStop({ jobs, profile, watch }: CronRunStopOptions): CronRunStop {
  const stoppingRef = useRef(new Map<string, PendingStop>())
  const [stoppingJobIds, setStoppingJobIds] = useState<ReadonlySet<string>>(() => new Set())
  const cronChangeTick = useStore($cronChangeTick)

  const publish = useCallback(() => setStoppingJobIds(new Set(stoppingRef.current.keys())), [])

  const settle = useCallback(
    (list: CronJob[] | null) => {
      if (!list) {
        return
      }

      const currentScope = cronRequestScope(profile)
      const listScope = getCronJobsSnapshotScope()
      let changed = false

      for (const [jobId, { executionId, scope, title }] of stoppingRef.current) {
        if (scope !== currentScope) {
          stoppingRef.current.delete(jobId)
          changed = true

          continue
        }

        const outcome =
          listScope === scope
            ? stopOutcome(
                list.find(candidate => candidate.id === jobId),
                executionId
              )
            : 'pending'

        if (outcome === 'pending') {
          continue
        }

        stoppingRef.current.delete(jobId)
        changed = true
        notify(
          outcome === 'cancelled'
            ? { kind: 'success', title: 'Cron run stopped', message: title }
            : { kind: 'info', title: 'Cron run finished before stop arrived', message: title }
        )
      }

      if (changed) {
        publish()
      }
    },
    [profile, publish]
  )

  useEffect(() => settle(jobs), [jobs, settle])

  const active = watch || stoppingJobIds.size > 0

  useEffect(() => {
    if (!active) {
      return
    }

    let timeoutId: number | undefined
    let disposed = false

    const poll = async () => {
      if (document.visibilityState === 'visible') {
        await refreshCronJobs(profile)
      }

      if (!disposed) {
        timeoutId = window.setTimeout(poll, LIVE_RUN_POLL_MS)
      }
    }

    timeoutId = window.setTimeout(poll, LIVE_RUN_POLL_MS)

    return () => {
      disposed = true
      window.clearTimeout(timeoutId)
    }
  }, [active, profile])

  useEffect(() => {
    if (cronChangeTick > 0) {
      void refreshCronJobs(profile)
    }
  }, [cronChangeTick, profile])

  const stop = useCallback(
    async (job: CronJob) => {
      if (stoppingRef.current.has(job.id)) {
        return
      }

      const title = truncateText(jobTitle(job), 60)
      const scope = cronRequestScope(profile)

      stoppingRef.current.set(job.id, { executionId: '', scope, title })
      publish()

      try {
        const { jobs: refreshed, value } = await mutateAndRefreshCronJobs(profile, () => cancelCronJobRun(job.id))

        if (value && !value.cancelled) {
          stoppingRef.current.delete(job.id)
          publish()
          notify({ kind: 'info', title: 'No live run to stop', message: title })

          return
        }

        if (value?.execution_id && stoppingRef.current.get(job.id)?.scope === scope) {
          stoppingRef.current.set(job.id, { executionId: value.execution_id, scope, title })
        }

        settle(refreshed)
      } catch (err) {
        stoppingRef.current.delete(job.id)
        publish()
        notifyError(err, 'Failed to stop cron run')
      }
    },
    [profile, publish, settle]
  )

  return { stop, stoppingJobIds }
}
