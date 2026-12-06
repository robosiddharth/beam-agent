import assert from 'node:assert/strict'
import os from 'node:os'
import path from 'node:path'

import { afterEach, test, vi } from 'vitest'

import { platformDefaultBeamHome, resolveDesktopBeamHome, resolveDesktopUserData } from './data-paths'
import { controlSocketPath } from './ssh-connection'

afterEach((): void => {
  vi.unstubAllEnvs()
})

test.skipIf(process.platform === 'win32')('local SSH sockets use the suffixed default root', (): void => {
  vi.stubEnv('BEAM_DATA_DIR_SUFFIX', 'magic-test')
  const socket: string = controlSocketPath('user', 'host', 22)

  assert.equal(path.dirname(socket), path.join(platformDefaultBeamHome(os.homedir()), 'desktop-ssh'))
})

test('default data roots append the suffix literally on each platform', (): void => {
  for (const platform of ['linux', 'darwin', 'win32'] as const) {
    const paths: typeof path = platform === 'win32' ? path.win32 : path.posix
    const home: string = platform === 'win32' ? 'C:\\Users\\test' : '/home/test'
    const local: string = paths.join(home, 'AppData', 'Local')
    const userData: string = paths.join(home, 'app-data', 'Beam')
    const base: string = platform === 'win32' ? paths.join(local, 'beam') : paths.join(home, '.beam')

    for (const suffix of ['', '-asdfasdf', 'magic-test', ' spaced ']) {
      const env: NodeJS.ProcessEnv = { LOCALAPPDATA: local, BEAM_DATA_DIR_SUFFIX: suffix }

      assert.equal(platformDefaultBeamHome(home, env, platform), base + suffix)
      assert.equal(resolveDesktopUserData(userData, env), userData + suffix)
      assert.equal(
        resolveDesktopBeamHome({ home, env, platform, directoryExists: (): boolean => false }),
        base + suffix
      )
    }
  }
})

test('explicit homes and userData retain precedence, and suffixed Windows homes never use legacy state', (): void => {
  const home: string = '/home/test'

  const env: NodeJS.ProcessEnv = {
    BEAM_DATA_DIR_SUFFIX: 'magic-test',
    BEAM_HOME: '/explicit/home',
    BEAM_DESKTOP_USER_DATA_DIR: '/explicit/electron'
  }

  assert.equal(resolveDesktopUserData('/default/electron', env), path.resolve(env.BEAM_DESKTOP_USER_DATA_DIR!))
  assert.equal(resolveDesktopBeamHome({ home, env, platform: 'linux' }), env.BEAM_HOME)
  delete env.BEAM_HOME
  assert.equal(resolveDesktopBeamHome({ home, env, platform: 'linux' }), '/explicit/electron/beam-home')

  // A pre-rename harness still exports the BEAM_ spelling of the same override;
  // a canonical bake wins when both are present.
  const legacy: NodeJS.ProcessEnv = { BEAM_DESKTOP_USER_DATA_DIR: '/legacy/electron' }
  assert.equal(resolveDesktopUserData('/default/electron', legacy), path.resolve('/legacy/electron'))
  assert.equal(resolveDesktopBeamHome({ home, env: legacy, platform: 'linux' }), '/legacy/electron/beam-home')
  assert.equal(
    resolveDesktopUserData('/default/electron', { ...legacy, BEAM_DESKTOP_USER_DATA_DIR: '/explicit/electron' }),
    path.resolve('/explicit/electron')
  )

  const windowsHome: string = 'C:\\Users\\test'
  const windowsEnv: NodeJS.ProcessEnv = { BEAM_DATA_DIR_SUFFIX: 'magic-test' }
  const expected: string = path.win32.join(windowsHome, 'AppData', 'Local', 'beammagic-test')

  assert.equal(
    resolveDesktopBeamHome({
      home: windowsHome,
      env: windowsEnv,
      platform: 'win32',
      directoryExists: (): boolean => true
    }),
    expected
  )
  assert.equal(
    resolveDesktopBeamHome({
      home: windowsHome,
      env: windowsEnv,
      platform: 'win32',
      readWindowsHome: (): string => 'C:\\custom'
    }),
    'C:\\custom'
  )
})

test('HERMES_HOME is never a fallback: only BEAM_HOME overrides the default', (): void => {
  const home: string = '/home/test'
  const env: NodeJS.ProcessEnv = { HERMES_HOME: '/legacy/home' }

  assert.equal(resolveDesktopBeamHome({ home, env, platform: 'linux' }), '/home/test/.beam')
})

test('an existing pre-rename home is migrated once, never preferred over BEAM_HOME', (): void => {
  const home: string = '/home/test'

  assert.equal(
    resolveDesktopBeamHome({
      home,
      env: {},
      platform: 'linux',
      directoryExists: (candidate: string): boolean => candidate === '/home/test/.hermes'
    }),
    '/home/test/.hermes'
  )
  assert.equal(
    resolveDesktopBeamHome({
      home,
      env: { BEAM_HOME: '/explicit/home' },
      platform: 'linux',
      directoryExists: (): boolean => true
    }),
    '/explicit/home'
  )
})
