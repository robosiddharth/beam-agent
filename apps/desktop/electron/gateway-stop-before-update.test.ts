import assert from 'node:assert/strict'

import { test } from 'vitest'

import { GATEWAY_STOP_ARGS, GATEWAY_STOP_TIMEOUT_MS, stopGatewayBeforeUpdate } from './gateway-stop-before-update'

const PYTHON = 'C:\\Users\\x\\beam\\beam-agent\\venv\\Scripts\\python.exe'
const HOME = 'C:\\Users\\x\\beam'
const MODULE = ['-m', 'beam_cli.main']

function fakeExec(ok: boolean) {
  return (_command: string, _args: string[], _options: unknown) => {
    if (!ok) {
      throw new Error('spawn ENOENT')
    }

    return Buffer.from('')
  }
}

test('non-Windows is a no-op and never invokes the engine', () => {
  const calls: Array<[string, string[]]> = []

  const ran = stopGatewayBeforeUpdate(PYTHON, HOME, {
    isWindows: false,
    existsSync: () => true,
    execFileSync: fakeExec(true) as never,
    spy: (c, a) => calls.push([c, a])
  })

  assert.equal(ran, false)
  assert.deepEqual(calls, [])
})

test('a missing interpreter returns false and does not exec', () => {
  const calls: Array<[string, string[]]> = []

  const ran = stopGatewayBeforeUpdate(PYTHON, HOME, {
    isWindows: true,
    existsSync: () => false,
    execFileSync: fakeExec(true) as never,
    spy: (c, a) => calls.push([c, a])
  })

  assert.equal(ran, false)
  assert.deepEqual(calls, [[PYTHON, [...GATEWAY_STOP_ARGS]]])
})

test('a live interpreter drains through the engine module and returns true', () => {
  let seenCommand = ''
  let seenArgs: string[] = []

  const ran = stopGatewayBeforeUpdate(
    PYTHON,
    HOME,
    {
      isWindows: true,
      existsSync: () => true,
      execFileSync: ((command: string, args: string[]) => {
        seenCommand = command
        seenArgs = args

        return Buffer.from('')
      }) as never
    },
    MODULE
  )

  assert.equal(ran, true)
  assert.equal(seenCommand, PYTHON)
  assert.deepEqual(seenArgs, ['-m', 'beam_cli.main', 'gateway', 'stop', '--all'])
})

test('a pre-rename launcher without a module prefix still gets the canonical drain argv', () => {
  let seenArgs: string[] = []

  const ran = stopGatewayBeforeUpdate(PYTHON, HOME, {
    isWindows: true,
    existsSync: () => true,
    execFileSync: ((_command: string, args: string[]) => {
      seenArgs = args

      return Buffer.from('')
    }) as never
  })

  assert.equal(ran, true)
  assert.deepEqual(seenArgs, ['gateway', 'stop', '--all'])
})

test('a failing child returns false (best-effort, never throws)', () => {
  const ran = stopGatewayBeforeUpdate(PYTHON, HOME, {
    isWindows: true,
    existsSync: () => true,
    execFileSync: fakeExec(false) as never
  })

  assert.equal(ran, false)
})

test('the child drains the desktop-resolved home with a hidden console and generous timeout', () => {
  let seenOptions: { env?: NodeJS.ProcessEnv; [key: string]: unknown } | undefined

  stopGatewayBeforeUpdate(PYTHON, HOME, {
    isWindows: true,
    existsSync: () => true,
    execFileSync: ((_c: string, _a: string[], options: { env?: NodeJS.ProcessEnv }) => {
      seenOptions = options

      return Buffer.from('')
    }) as never
  })

  const { env, ...rest } = seenOptions ?? {}

  assert.deepEqual(rest, {
    timeout: GATEWAY_STOP_TIMEOUT_MS,
    windowsHide: true,
    stdio: 'ignore',
    encoding: 'utf8'
  })
  assert.equal(env?.BEAM_HOME, HOME, 'without the pin the child drains Python\'s platform default, not the desktop home')
})
