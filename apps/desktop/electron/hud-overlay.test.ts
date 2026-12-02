import assert from 'node:assert/strict'

import { test } from 'vitest'

import { applyHudElectronOverlay } from './hud-overlay'

test('macOS uses the floating window level, screenshot protection, and all-spaces visibility', () => {
  const calls: string[] = []

  const win = {
    setAlwaysOnTop(flag: boolean, level?: string) {
      calls.push(`alwaysOnTop:${flag}:${level}`)
    },
    setContentProtection(flag: boolean) {
      calls.push(`contentProtection:${flag}`)
    },
    setVisibleOnAllWorkspaces(visible: boolean, options?: { visibleOnFullScreen?: boolean }) {
      calls.push(`allWorkspaces:${visible}:${options?.visibleOnFullScreen === true}`)
    }
  }

  applyHudElectronOverlay(win, 'darwin')

  assert.deepEqual(calls, ['alwaysOnTop:true:floating', 'contentProtection:true', 'allWorkspaces:true:true'])
})

test('Linux and Windows set screen-saver level and screenshot protection', () => {
  for (const platform of ['linux', 'win32']) {
    const calls: string[] = []

    const win = {
      setAlwaysOnTop(flag: boolean, level?: string) {
        calls.push(`alwaysOnTop:${flag}:${level}`)
      },
      setContentProtection(flag: boolean) {
        calls.push(`contentProtection:${flag}`)
      },
      setVisibleOnAllWorkspaces() {
        calls.push('allWorkspaces')
      }
    }

    applyHudElectronOverlay(win, platform)

    assert.deepEqual(calls, ['alwaysOnTop:true:screen-saver', 'contentProtection:true'])
  }
})
