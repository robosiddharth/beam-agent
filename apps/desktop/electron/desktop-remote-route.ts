import { connectionScopeKey, normalizeSshConfig, profileSshOverride } from './connection-config'
import type { ConnectionRegistry } from './connection-registry'
import { matchingConnectionId } from './connection-route-identity'

type RouteSource = 'profile' | 'registry' | 'settings'

interface SshRouteConfig {
  host: string
  keyPath?: string
  mode: 'ssh'
  port?: number
  remoteBeamPath?: string
  remoteProfile?: string
  user?: string
}

export type DesktopRemoteRoute = {
  connectionId?: string
  kind: 'ssh'
  source: RouteSource
  ssh: SshRouteConfig
  token?: unknown
}

export interface DesktopRemoteRouteInput {
  config: Record<string, any>
  profile?: null | string
  registry: ConnectionRegistry
}

function withConnectionId<T extends object>(route: T, connectionId?: string): T & { connectionId?: string } {
  return connectionId ? { ...route, connectionId } : route
}

/**
 * Pool key used by v1 settings/profile SSH (`sshConnections`).
 *
 * Bootstrap stores the tunnel under sshScopeKey(profile or null).
 * resolveDesktopRemoteRoute may also stamp a registry connectionId when
 * the host matches a v2 row. That id is identity, not the pool key.
 * Looking up backendScopeKey(connectionId, profile) misses the live tunnel.
 */
export function v1SshTerminalPoolKey(route: { source: string }, profile?: null | string): string {
  if (route.source === 'profile') {
    return connectionScopeKey(profile) || ''
  }

  return ''
}

/**
 * Select one remote route with the existing precedence and freeze any exact
 * registry identity before I/O. A null result means the profile resolves
 * locally. Invalid dial data remains the dialler's error.
 */
export function resolveDesktopRemoteRoute({
  config,
  profile,
  registry
}: DesktopRemoteRouteInput): DesktopRemoteRoute | null {
  const profileKey = connectionScopeKey(profile)
  const profileConfig = profileKey ? config.profiles?.[profileKey] : null
  const sshOverride = profileSshOverride(config, profile)

  if (sshOverride) {
    const route = { ...sshOverride, kind: 'ssh' as const }

    return withConnectionId(
      {
        kind: 'ssh' as const,
        source: 'profile' as const,
        ssh: sshOverride,
        token: profileConfig?.token
      },
      matchingConnectionId(registry, route, 'unique')
    )
  }

  if (config.mode === 'ssh') {
    const ssh = normalizeSshConfig({ mode: 'ssh', ...(config.remote || {}) })

    if (!ssh) {
      throw new Error('SSH remote mode is selected but no host is configured.')
    }

    const route = { ...ssh, kind: 'ssh' as const }

    return withConnectionId(
      { kind: 'ssh' as const, source: 'settings' as const, ssh, token: config.remote?.token },
      matchingConnectionId(registry, route, 'primary')
    )
  }

  // Registry-primary fallback: "Make primary" on a registered SSH gateway only
  // rewrites connections.json — the v1 config.mode stays 'local'.
  return resolveRegistryPrimaryRoute(registry)
}

/**
 * Lowest-precedence rung: the v2 registry PRIMARY's own transport. Returns
 * null unless the primary names an SSH entry.
 */
function resolveRegistryPrimaryRoute(registry: ConnectionRegistry): DesktopRemoteRoute | null {
  const primaryId = String(registry?.primary || '').trim()

  if (!primaryId) {
    return null
  }

  const entry = (registry.connections || []).find(connection => connection.id === primaryId)

  if (!entry || entry.kind !== 'ssh') {
    return null
  }

  const ssh = normalizeSshConfig({ ...entry, mode: 'ssh' })

  if (!ssh) {
    return null
  }

  return { connectionId: entry.id, kind: 'ssh', source: 'registry', ssh, token: entry.token }
}

/**
 * Boot target when the user asked to launch the registry primary. Returns null
 * for last-used mode and for a local primary — those keep the local spawn.
 * Ignores legacy connection.json mode, which must not override this choice.
 */
export function registryPrimaryBootRoute(registry: ConnectionRegistry): DesktopRemoteRoute | null {
  if (registry?.launchMode !== 'primary') {
    return null
  }

  return resolveRegistryPrimaryRoute(registry)
}
