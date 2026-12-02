export type ParentWatchdogEnv = {
  BEAM_PARENT_PID: string
  BEAM_PARENT_START_MARKER?: string
  BEAM_PARENT_NONCE?: string
  /** Spawn tag consumed by beam_cli.process_identity (`v1:<install>:<purpose>:<spawner_pid>:<spawner_create_s>`).
   *  Install is `-` (unknown) from the Desktop — the Python side scopes by
   *  venv membership, so the tag only needs lineage, not install identity. */
  BEAM_SPAWN?: string
}

export interface ParentStartMarkerResolverOptions {
  load: () => Promise<string>
  onError?: (error: unknown) => void
}

/**
 * Build the cross-runtime marker for Electron's own process without spawning
 * an OS helper. Electron reports milliseconds since the Unix epoch; the Python
 * watchdog converts its exact Windows FILETIME to the same representation.
 */
export function electronProcessStartMarker(pid: number, ownPid: number, creationTime: unknown): string | null {
  if (pid !== ownPid || typeof creationTime !== 'number' || !Number.isFinite(creationTime)) {
    return null
  }

  const milliseconds = Math.trunc(creationTime)

  if (!Number.isSafeInteger(milliseconds) || milliseconds <= 0) {
    return null
  }

  return `winms:${milliseconds}`
}

/** Cache a successful parent marker while allowing a transient failure to retry. */
export function createParentStartMarkerResolver(options: ParentStartMarkerResolverOptions) {
  let cached: Promise<string> | null = null

  return async (): Promise<string | null> => {
    const attempt = cached ?? Promise.resolve().then(options.load)
    cached = attempt

    try {
      return await attempt
    } catch (err) {
      // Report once per failed probe: the caller that still owns the cache
      // entry is the single owner of the diagnostic.
      if (cached === attempt) {
        cached = null
        options.onError?.(err)
      }

      return null
    }
  }
}

/**
 * Keep the watchdog's marker and nonce atomic. A failed marker probe degrades
 * to the legacy PID-only watchdog instead of preventing the backend spawn.
 */
export function parentWatchdogEnv(pid: number, startMarker: string | null, nonce: string): ParentWatchdogEnv {
  if (!Number.isInteger(pid) || pid <= 0) {
    throw new Error('Parent watchdog requires a positive process ID.')
  }

  const env: ParentWatchdogEnv = { BEAM_PARENT_PID: String(pid) }
  env.BEAM_SPAWN = spawnTag(pid, startMarker)

  if (startMarker === '' || nonce === '') {
    throw new Error('Parent watchdog marker and nonce must be non-empty.')
  }

  if (!startMarker) {
    return env
  }

  env.BEAM_PARENT_START_MARKER = startMarker
  env.BEAM_PARENT_NONCE = nonce

  return env
}

/** Build the `BEAM_SPAWN` tag mirrored by beam_cli/process_identity.py.
 *  The Desktop only ever spawns backend servers, so purpose is `serve`; the
 *  spawner create-time is derived from the same `winms:` marker the parent
 *  watchdog uses (an unreadable marker is `-`, never a guessed instant).
 */
export function spawnTag(pid: number, startMarker: string | null): string {
  const winms = /^winms:(\d+)$/.exec(String(startMarker ?? ''))

  if (!winms) {
    return `v1:-:serve:${pid}:-`
  }

  const milliseconds = Number(winms[1])
  const seconds = `${Math.floor(milliseconds / 1000)}.${String(milliseconds % 1000).padStart(3, '0')}`

  return `v1:-:serve:${pid}:${seconds}`
}

