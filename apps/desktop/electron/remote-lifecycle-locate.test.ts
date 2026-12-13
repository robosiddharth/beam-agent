import assert from 'node:assert/strict'
import test from 'node:test'

import { locateBeam } from './remote-lifecycle'

type SshRunner = Parameters<typeof locateBeam>[0]

function fakeSsh(rules: Array<[RegExp, string]>): SshRunner & { calls: string[] } {
  const calls: string[] = []
  return {
    calls,
    async exec(command: string) {
      calls.push(command)
      for (const [pattern, stdout] of rules) {
        if (pattern.test(command)) {
          return { code: 0, stdout, stderr: '' }
        }
      }
      return { code: 1, stdout: '', stderr: '' }
    }
  }
}

test('locateBeam prefers the bootstrap-complete marker launcher first', async () => {
  const ssh = fakeSsh([
    [/\.beam-bootstrap-complete/, JSON.stringify({ launcher: '/home/u/.beam/beam-agent/.beam/bin/beam' })],
    [/\[ -x \/home\/u\/\.beam\/beam-agent\/\.beam\/bin\/beam/, 'OK'],
    [/command -v beam/, '/home/u/.local/bin/beam\n']
  ])

  assert.equal(await locateBeam(ssh, ''), '/home/u/.beam/beam-agent/.beam/bin/beam')
})

test('locateBeam derives private launcher from installRoot in bootstrap-complete marker', async () => {
  const ssh = fakeSsh([
    [/\.beam-bootstrap-complete/, JSON.stringify({ installRoot: '/srv/beam' })],
    [/\[ -x \/srv\/beam\/\.beam\/bin\/beam/, 'OK']
  ])

  assert.equal(await locateBeam(ssh, ''), '/srv/beam/.beam/bin/beam')
})

test('locateBeam prefers the private .beam/bin/beam path before legacy public probes', async () => {
  const ssh = fakeSsh([
    [/\.beam-bootstrap-complete/, ''],
    [/\[ -x .*\.beam\/beam-agent\/\.beam\/bin\/beam/, 'OK'],
    [/command -v beam/, '/home/u/.local/bin/beam\n']
  ])

  assert.equal(await locateBeam(ssh, ''), '~/.beam/beam-agent/.beam/bin/beam')
})
