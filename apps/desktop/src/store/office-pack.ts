/**
 * Beam Office Pack — renderer mirror of a main-owned machine fact.
 *
 * Main is authoritative for whether the pack is installed (it owns the
 * directory and the serving protocol); this store caches that status for the
 * UI and drives install/uninstall through the typed bridge. Scope: global to
 * the app — the pack is per-machine, not per-profile or per-window.
 */

import { atom, computed, onMount } from 'nanostores'

import type { OfficePackApp } from '../../electron/office-pack'

export type OfficePackInstallPhase = 'idle' | 'downloading' | 'extracting' | 'error'

export interface OfficePackState {
  status: 'unknown' | 'not-installed' | 'installed'
  manifest: { name: string; version: string; basedOn?: string; apps: OfficePackApp[] } | null
  /** Set while an install runs; drives the progress UI and the busy gates. */
  install: {
    active: boolean
    phase: OfficePackInstallPhase
    received: number | null
    total: number | null
    message: string | null
  }
}

const initialInstall: OfficePackState['install'] = {
  active: false,
  phase: 'idle',
  received: null,
  total: null,
  message: null
}

export const $officePack = atom<OfficePackState>({
  status: 'unknown',
  manifest: null,
  install: initialInstall
})

export const $officePackInstalled = computed($officePack, state => state.status === 'installed')

export function officePackApps(): OfficePackApp[] {
  return $officePack.get().manifest?.apps ?? []
}

export async function refreshOfficePackStatus(): Promise<void> {
  const bridge = window.beamDesktop?.officePack

  if (!bridge) {
    $officePack.set({ status: 'not-installed', manifest: null, install: initialInstall })

    return
  }

  const status = await bridge.status()
  $officePack.set({
    status: status.installed ? 'installed' : 'not-installed',
    manifest: status.installed ? status.manifest : null,
    install: $officePack.get().install
  })
}

export async function installOfficePack(sourceUrl?: string): Promise<void> {
  const bridge = window.beamDesktop?.officePack

  if (!bridge || $officePack.get().install.active) {
    return
  }
  $officePack.set({
    ...$officePack.get(),
    install: { active: true, phase: 'downloading', received: null, total: null, message: null }
  })

  try {
    const status = await bridge.install(sourceUrl)

    if (!status.installed) {
      throw new Error('Install ended without a verified pack')
    }
    $officePack.set({
      status: 'installed',
      manifest: status.manifest,
      install: { active: false, phase: 'idle', received: null, total: null, message: null }
    })
  } catch (error) {
    $officePack.set({
      ...$officePack.get(),
      install: {
        active: false,
        phase: 'error',
        received: null,
        total: null,
        message: error instanceof Error ? error.message : String(error)
      }
    })
  }
}

export async function uninstallOfficePack(): Promise<void> {
  const bridge = window.beamDesktop?.officePack

  if (!bridge) {
    return
  }
  await bridge.uninstall()
  await refreshOfficePackStatus()
}

onMount($officePack, () => {
  void refreshOfficePackStatus()
  const bridge = window.beamDesktop?.officePack

  const off = bridge?.onProgress(payload => {
    if (payload.phase === 'downloading') {
      $officePack.set({
        ...$officePack.get(),
        install: { active: true, phase: 'downloading', received: payload.received, total: payload.total, message: null }
      })
    } else if (payload.phase === 'extracting') {
      $officePack.set({
        ...$officePack.get(),
        install: { active: true, phase: 'extracting', received: null, total: null, message: null }
      })
    }
    // 'done' and 'error' are handled by the install() promise path.
  })

  return () => off?.()
})
