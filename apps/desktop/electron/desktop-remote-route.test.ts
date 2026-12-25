import assert from 'node:assert/strict'

import { test } from 'vitest'

import { normalizeRegistry, REGISTRY_VERSION } from './connection-registry'
import { backendScopeKey } from './connection-registry'
import { registryPrimaryBootRoute, resolveDesktopRemoteRoute, v1SshTerminalPoolKey } from './desktop-remote-route'

const tokenA = { encoding: 'plain', value: 'token-a' }

function registry(primary: string, connections: Record<string, unknown>[]) {
  return normalizeRegistry({
    version: REGISTRY_VERSION,
    primary,
    connections: [{ id: 'local', kind: 'local', label: 'This device' }, ...connections]
  })
}

test('profile SSH identity includes port, key, paths, and remote profile', () => {
  const ssh = {
    mode: 'ssh',
    host: 'box.test',
    user: 'beam',
    port: 2222,
    keyPath: '/keys/a',
    remoteBeamPath: '/srv/beam',
    remoteProfile: 'worker'
  }

  const route = resolveDesktopRemoteRoute({
    config: { mode: 'local', profiles: { worker: ssh } },
    profile: 'worker',
    registry: registry('local', [
      { id: 'wrong-port', kind: 'ssh', label: 'Wrong port', ...ssh, port: 22 },
      { id: 'worker-ssh', kind: 'ssh', label: 'Worker SSH', ...ssh }
    ])
  })

  assert.equal(route?.kind, 'ssh')
  assert.equal(route?.connectionId, 'worker-ssh')
})

test('profile SSH route fails closed when any dial field differs', () => {
  const ssh = {
    mode: 'ssh',
    host: 'box.test',
    user: 'beam',
    port: 2222,
    keyPath: '/keys/a',
    remoteBeamPath: '/srv/beam',
    remoteProfile: 'worker'
  }

  const variants = [
    { ...ssh, port: 2200 },
    { ...ssh, keyPath: '/keys/b' },
    { ...ssh, remoteBeamPath: '/opt/beam' },
    { ...ssh, remoteProfile: 'default' },
    { ...ssh, user: 'other' }
  ]

  for (const [index, variant] of variants.entries()) {
    const route = resolveDesktopRemoteRoute({
      config: { mode: 'local', profiles: { worker: ssh } },
      profile: 'worker',
      registry: registry('local', [{ id: `ssh-${index}`, kind: 'ssh', label: `SSH ${index}`, ...variant }])
    })

    assert.equal(route?.connectionId, undefined)
  }
})

test('global SSH treats an omitted port as 22 and checks the primary route', () => {
  const route = resolveDesktopRemoteRoute({
    config: { mode: 'ssh', remote: { mode: 'ssh', host: 'box.test', user: 'beam' } },
    registry: registry('ssh-primary', [
      { id: 'ssh-primary', kind: 'ssh', label: 'SSH primary', host: 'box.test', user: 'beam', port: 22 }
    ])
  })

  assert.equal(route?.kind, 'ssh')
  assert.equal(route?.connectionId, 'ssh-primary')
})

test('v1 settings SSH pool key ignores registry identity tags', () => {
  const route = resolveDesktopRemoteRoute({
    config: { mode: 'ssh', remote: { mode: 'ssh', host: 'box.test', user: 'beam' } },
    profile: 'worker',
    registry: registry('ssh-primary', [
      { id: 'ssh-primary', kind: 'ssh', label: 'SSH primary', host: 'box.test', user: 'beam', port: 22 }
    ])
  })

  assert.ok(route)
  assert.equal(route.kind, 'ssh')
  assert.equal(route.connectionId, 'ssh-primary')
  assert.equal(v1SshTerminalPoolKey(route, 'worker'), '')
  assert.notEqual(v1SshTerminalPoolKey(route, 'worker'), backendScopeKey(route.connectionId, 'worker'))
})

test('v1 profile SSH pool key is the profile, not conn:id::profile', () => {
  const ssh = {
    mode: 'ssh',
    host: 'box.test',
    user: 'beam',
    port: 2222,
    keyPath: '/keys/a',
    remoteBeamPath: '/srv/beam',
    remoteProfile: 'worker'
  }

  const route = resolveDesktopRemoteRoute({
    config: { mode: 'local', profiles: { worker: ssh } },
    profile: 'worker',
    registry: registry('local', [{ id: 'worker-ssh', kind: 'ssh', label: 'Worker SSH', ...ssh }])
  })

  assert.ok(route)
  assert.equal(route.kind, 'ssh')
  assert.equal(route.connectionId, 'worker-ssh')
  assert.equal(v1SshTerminalPoolKey(route, 'worker'), 'worker')
  assert.notEqual(v1SshTerminalPoolKey(route, 'worker'), backendScopeKey(route.connectionId, 'worker'))
})

test('profile SSH wins over a different registry primary SSH route', () => {
  const route = resolveDesktopRemoteRoute({
    config: {
      mode: 'ssh',
      remote: { mode: 'ssh', host: 'global-box.test', user: 'beam' },
      profiles: {
        worker: { mode: 'ssh', host: 'worker-box.test', user: 'beam' }
      }
    },
    profile: 'worker',
    registry: registry('global-ssh', [
      { id: 'global-ssh', kind: 'ssh', label: 'Global SSH', host: 'global-box.test', user: 'beam' },
      { id: 'worker-ssh', kind: 'ssh', label: 'Worker SSH', host: 'worker-box.test', user: 'beam' }
    ])
  })

  assert.equal(route?.kind, 'ssh')
  assert.equal(route?.source, 'profile')
  assert.equal(route?.connectionId, 'worker-ssh')
})

test('local route does not inherit an unrelated registry SSH connection', () => {
  const route = resolveDesktopRemoteRoute({
    config: { mode: 'local' },
    registry: registry('local', [
      { id: 'unused-ssh', kind: 'ssh', label: 'Unused SSH', host: 'box.test', user: 'beam' }
    ])
  })

  assert.equal(route, null)
})

test('local config without overrides returns null', () => {
  assert.equal(resolveDesktopRemoteRoute({ config: { mode: 'local' }, registry: registry('local', []) }), null)
})

// --- Registry-primary transport gating (#91564 / #90316) ---
//
// "Make primary" on a registered remote gateway only writes connections.json;
// the v1 config.mode stays 'local'. The route resolver must still expose that
// remote transport, or startBeam() spawns a loopback `beam serve` the
// desktop never uses (duplicated MCP sets, port squat, respawn-on-poll).

test('falls back to an SSH registry primary when the v1 mode is local', () => {
  const route = resolveDesktopRemoteRoute({
    config: { mode: 'local' },
    profile: null,
    registry: registry('spark', [
      { id: 'spark', kind: 'ssh', label: 'Spark', host: 'spark1', user: 'tek', port: 2222, token: tokenA }
    ])
  })

  assert.equal(route?.kind, 'ssh')
  assert.equal(route?.source, 'registry')
  assert.equal(route?.connectionId, 'spark')
  assert.equal((route as any)?.ssh?.host, 'spark1')
  assert.equal((route as any)?.ssh?.port, 2222)
})

test('a LOCAL registry primary keeps resolving local (null route)', () => {
  const route = resolveDesktopRemoteRoute({
    config: { mode: 'local' },
    profile: null,
    registry: registry('local', [
      { id: 'spark', kind: 'ssh', label: 'Spark', host: 'spark1', user: 'tek', port: 2222, token: tokenA }
    ])
  })

  assert.equal(route, null)
})

test('launchMode=primary selects the registry SSH primary and ignores a local v1 mode', () => {
  const route = registryPrimaryBootRoute(
    registry('spark', [
      { id: 'spark', kind: 'ssh', label: 'Spark', host: 'spark1', user: 'tek', port: 2222, token: tokenA }
    ])
  )

  assert.equal(route?.kind, 'ssh')
  assert.equal(route?.source, 'registry')
  assert.equal(route?.connectionId, 'spark')
})

test('launchMode=last-used does not force the registry primary before a local spawn', () => {
  const route = registryPrimaryBootRoute(
    normalizeRegistry({
      version: REGISTRY_VERSION,
      primary: 'spark',
      launchMode: 'last-used',
      connections: [
        { id: 'local', kind: 'local', label: 'This device' },
        { id: 'spark', kind: 'ssh', label: 'Spark', host: 'spark1', user: 'tek', port: 2222, token: tokenA }
      ]
    })
  )

  assert.equal(route, null)
})
