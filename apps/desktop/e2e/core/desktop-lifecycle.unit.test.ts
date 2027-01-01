import type { ElectronApplication, Page } from '@playwright/test'
import { afterEach, expect, it, vi } from 'vitest'

import { closeDesktop, observeTranscript } from './desktop-lifecycle'

const stuck = () => new Promise<never>(() => {})
function fixture() {
  const child = { exitCode: null as number | null, signalCode: null, kill: vi.fn() }
  const app = {
    close: vi.fn(() => new Promise<void>((_, reject) => setTimeout(() => reject(new Error('late close')), 16000))),
    process: () => child,
    evaluate: vi.fn(async () => true)
  }
  const page = { evaluate: vi.fn(stuck) }
  return { child, app: app as unknown as ElectronApplication, page: page as unknown as Page }
}

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

it('reports a stuck quit and stops only a still-running test child', async () => {
  vi.useFakeTimers()
  const { app, child } = fixture()
  const closed = expect(closeDesktop(app)).rejects.toThrow('15 seconds')
  await vi.advanceTimersByTimeAsync(16000)
  expect(child.kill).toHaveBeenCalledWith('SIGKILL')
  await closed
})

it('leaves an exited process alone when the driver never reports close', async () => {
  vi.useFakeTimers()
  const { app, child } = fixture()
  const closed = expect(closeDesktop(app)).rejects.toThrow('15 seconds')
  child.exitCode = 0
  await vi.advanceTimersByTimeAsync(16000)
  await closed
  expect(child.kill).not.toHaveBeenCalled()
})

it('records process responsiveness without hiding a transcript failure', async () => {
  vi.useFakeTimers()
  const { app, page } = fixture()
  const log = vi.spyOn(console, 'warn').mockImplementation(() => {})
  const read = new Promise<void>((_, reject) => setTimeout(() => reject(new Error('missing transcript')), 30000))
  const result = expect(observeTranscript(app, page, () => read)).rejects.toThrow('missing transcript')
  await vi.advanceTimersByTimeAsync(21000)
  expect(log).toHaveBeenCalledWith(expect.stringContaining('main=responsive renderer=pending'))
  await vi.advanceTimersByTimeAsync(9000)
  await result
})

it('leaves quick reads untouched and clears the timer', async () => {
  vi.useFakeTimers()
  const { app, page } = fixture()
  expect(await observeTranscript(app, page, async () => 42)).toBe(42)
  expect(vi.getTimerCount()).toBe(0)
  expect(app.evaluate).not.toHaveBeenCalled()
  expect(page.evaluate).not.toHaveBeenCalled()
})
