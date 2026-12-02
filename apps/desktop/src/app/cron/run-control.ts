import type { CronJob } from '@/types/beam'

const IN_FLIGHT_STATUSES = new Set(['claimed', 'running'])

type RunFields = Pick<CronJob, 'latest_execution' | 'live_execution'>

export function jobRunInFlight(job: RunFields): boolean {
  return IN_FLIGHT_STATUSES.has(job.latest_execution?.status ?? '') || Boolean(job.live_execution)
}

export type StopOutcome = 'cancelled' | 'finished' | 'pending'

export function stopOutcome(job: RunFields | undefined, executionId: string): StopOutcome {
  if (!job) {
    return 'cancelled'
  }

  if (executionId) {
    const target = [job.live_execution, job.latest_execution].find(execution => execution?.id === executionId)

    if (!target) {
      return 'cancelled'
    }

    if (IN_FLIGHT_STATUSES.has(target.status ?? '')) {
      return 'pending'
    }

    return target.status === 'cancelled' ? 'cancelled' : 'finished'
  }

  if (jobRunInFlight(job)) {
    return 'pending'
  }

  return job.latest_execution?.status === 'cancelled' ? 'cancelled' : 'finished'
}

const TRIGGER_CLOCK_SLACK_MS = 2000

export function jobRunLive(job: RunFields, triggerStartedAt?: number): boolean {
  if (jobRunInFlight(job)) {
    return true
  }

  if (triggerStartedAt === undefined) {
    return false
  }

  const claimedAt = Date.parse(job.latest_execution?.claimed_at ?? '')

  return !(claimedAt >= triggerStartedAt - TRIGGER_CLOCK_SLACK_MS)
}

export function jobLastCancelReason(job: Pick<CronJob, 'latest_execution'>): null | string {
  const execution = job.latest_execution

  return execution?.status === 'cancelled' ? (execution.error ?? '').trim() : null
}

export type CatchUpChoice = 'default' | 'run' | 'skip'

export const CATCH_UP_CHOICES: readonly CatchUpChoice[] = ['default', 'run', 'skip']

export function catchUpChoice(value: boolean | null | undefined): CatchUpChoice {
  return value === true ? 'run' : value === false ? 'skip' : 'default'
}

export function catchUpValue(choice: CatchUpChoice): boolean | null {
  return choice === 'run' ? true : choice === 'skip' ? false : null
}
