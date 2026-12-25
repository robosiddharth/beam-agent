import assert from 'node:assert/strict'

import { test } from 'vitest'

import { serveBackendArgs } from './backend-command'

test('serveBackendArgs drops a profile value that is not a valid profile id', () => {
  // The roster/SSH bridge can hand us unvalidated values (a numeric id, an empty
  // string, a display label): a non-slug must never reach the backend spawn argv,
  // where it would bootstrap a phantom profile directory (#88842).
  const base = ['serve', '--host', '127.0.0.1', '--port', '0']
  assert.deepEqual(serveBackendArgs(0 as unknown as string), base)
  assert.deepEqual(serveBackendArgs(''), base)
  assert.deepEqual(serveBackendArgs('   '), base)
  assert.deepEqual(serveBackendArgs('Not A Slug!'), base)
})

test('serveBackendArgs keeps a valid profile id pinned, normalized like the CLI', () => {
  assert.deepEqual(serveBackendArgs('worker'), ['--profile', 'worker', 'serve', '--host', '127.0.0.1', '--port', '0'])
  assert.deepEqual(serveBackendArgs('a-1_b'), ['--profile', 'a-1_b', 'serve', '--host', '127.0.0.1', '--port', '0'])
  assert.deepEqual(serveBackendArgs('  Worker  '), [
    '--profile',
    'worker',
    'serve',
    '--host',
    '127.0.0.1',
    '--port',
    '0'
  ])
  assert.deepEqual(serveBackendArgs('default'), ['--profile', 'default', 'serve', '--host', '127.0.0.1', '--port', '0'])
})
