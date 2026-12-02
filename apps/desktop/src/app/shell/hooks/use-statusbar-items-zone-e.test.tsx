import { renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it } from 'vitest'

import { SETTINGS_ROUTE } from '@/app/routes'
import { en } from '@/i18n/en'
import { sanitizePlatformModifiers } from '@/lib/keybinds/combo'
import { isMacPlatform } from '@/lib/platform'
import { $desktopVersion, $updateApply, $updateStatus } from '@/store/updates'

import { useStatusbarItems } from './use-statusbar-items'

const wrapper = ({ children }: { children: ReactNode }) => <MemoryRouter>{children}</MemoryRouter>

const copy = en.shell.statusbar

const READY_INFERENCE = { checksDisagree: false, ready: true, reason: null, source: 'runtime_check' as const }

function items(overrides: { gatewayState?: string; inferenceStatus?: unknown } = {}) {
  return renderHook(
    () =>
      useStatusbarItems({
        agentsOpen: false,
        changeSessionCwd: async () => {},
        chatOpen: true,
        commandCenterOpen: false,
        extraLeftItems: [],
        extraRightItems: [],
        freshDraftReady: false,
        gatewayState: 'open',
        inferenceStatus: null,
        openAgents: () => {},
        openCommandCenterSection: () => {},
        requestGateway: async () => undefined as never,
        statusSnapshot: null,
        toggleCommandCenter: () => {},
        ...overrides
      } as never),
    { wrapper }
  )
}

afterEach(() => {
  $desktopVersion.set(null)
  $updateApply.set({ applying: false, command: null, error: null, log: [], message: '', percent: null, stage: 'idle' })
  $updateStatus.set(null)
})

describe('Zone E — Telemetry Status Bar & Windows Native Polish', () => {
  it('renders warm interactive amber setup pill when backend needs configuration', () => {
    const { result } = items({
      inferenceStatus: { checksDisagree: false, ready: false, reason: 'API key required', source: 'runtime_check' }
    })

    const gatewayItem = result.current.leftStatusbarItems.find(item => item.id === 'gateway-health')
    expect(gatewayItem).toBeDefined()
    expect(gatewayItem?.label).toBe(copy.gatewayNeedsSetupAction)
    expect(gatewayItem?.variant).toBe('action')
    expect(gatewayItem?.to).toBe(`${SETTINGS_ROUTE}?tab=providers`)
    expect(gatewayItem?.className).toContain('text-[var(--beam-warning,#E5A93C)]')
    expect(gatewayItem?.className).toContain('rounded-[4px]')
  })

  it('renders subtle green ready indicator and the connected label when connected and ready', () => {
    const { result } = items({ inferenceStatus: READY_INFERENCE })

    const gatewayItem = result.current.leftStatusbarItems.find(item => item.id === 'gateway-health')
    expect(gatewayItem).toBeDefined()
    expect(gatewayItem?.label).toBe(copy.gatewayReadyLabel)
    expect(gatewayItem?.variant).toBe('menu')
    expect(gatewayItem?.className).toContain('text-[var(--beam-text-secondary,#8E96A8)]')
    // The ready dot is the icon slot: 6px (#3FB950) with a glow.
    expect(gatewayItem?.icon).toBeTruthy()
  })

  it('sanitizes version string to a clean badge stripping .dirty noise and exposes build details in the tooltip', () => {
    $desktopVersion.set({
      appVersion: 'v0.1.0-beta.dirty',
      commit: 'f83a9e912345678',
      electronVersion: '33.2.1',
      beamRoot: '/app',
      nodeVersion: '20.18.0',
      platform: 'win32'
    })
    $updateStatus.set({
      behind: 0,
      branch: 'main',
      currentSha: 'f83a9e9',
      supported: true,
      updateAvailable: false
    })

    const { result } = items()

    const versionItem = result.current.statusbarItems.find(item => item.id === 'version-client')
    expect(versionItem).toBeDefined()
    expect(versionItem?.label).toBe('v0.1.0 (beta)')
    expect(versionItem?.className).toContain('font-mono')
    expect(versionItem?.className).toContain('text-[11px]')
    expect(versionItem?.title).toContain('Commit: f83a9e9')
    expect(versionItem?.title).toContain('Electron: v33.2.1')
    expect(versionItem?.title).toContain('Node: v20.18.0')
  })

  it('keeps an untagged local build identifiable by its stamped commit', () => {
    // A local checkout with no release tag stamps `appVersion: git.<sha>` and
    // the update feed has not answered (needs_setup). The badge must name the
    // build instead of rendering `vgit.435d268` or disappearing.
    $desktopVersion.set({
      appVersion: 'git.435d268',
      commit: '435d268a07f110e48cd6edae87d4a987dd4dce45',
      electronVersion: '39.2.7',
      beamRoot: '/app',
      nodeVersion: '24.14.1',
      platform: 'win32'
    })

    const { result } = items()

    const versionItem = result.current.statusbarItems.find(item => item.id === 'version-client')
    expect(versionItem?.label).toBe('435d268')
    expect(versionItem?.label).not.toContain('git.')
    expect(versionItem?.hidden).toBeFalsy()
    expect(versionItem?.title).toContain('Commit: 435d268')
  })

  it('purges macOS Apple modifier glyphs off macOS', () => {
    const sanitized = sanitizePlatformModifiers('Press ⌘K or ⌥⇧S to open')

    if (isMacPlatform()) {
      expect(sanitized).toBe('Press ⌘K or ⌥⇧S to open')
    } else {
      expect(sanitized).toBe('Press CtrlK or AltShiftS to open')
      expect(sanitized).not.toMatch(/[⌘⌥⇧⌃]/)
    }
  })
})
