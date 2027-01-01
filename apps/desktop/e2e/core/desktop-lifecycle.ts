import type { ElectronApplication, Page } from '@playwright/test'

/** Keep a wedged driver from consuming the rest of the worker's teardown window. */
export async function closeDesktop(app: ElectronApplication): Promise<void> {
  const child = app.process()
  let deadline: ReturnType<typeof setTimeout> | undefined

  try {
    await Promise.race([
      app.close(),
      new Promise<never>((_, reject) => {
        deadline = setTimeout(() => {
          reject(new Error('Electron did not close within 15 seconds'))

          if (child.exitCode === null && child.signalCode === null) {
            child.kill('SIGKILL')
          }
        }, 15_000)
      })
    ])
  } finally {
    clearTimeout(deadline)
  }
}

/** Probe only slow reads. Neither probe can block or replace the original assertion. */
export async function observeTranscript<T>(app: ElectronApplication, page: Page, read: () => Promise<T>): Promise<T> {
  let report: ReturnType<typeof setTimeout> | undefined
  const probe = setTimeout(() => {
    let main = 'pending'
    let renderer = 'pending'
    void app
      .evaluate(() => true)
      .then(
        () => {
          main = 'responsive'
        },
        () => {
          main = 'unavailable'
        }
      )
    void page
      .evaluate(() => true)
      .then(
        () => {
          renderer = 'responsive'
        },
        () => {
          renderer = 'unavailable'
        }
      )
    report = setTimeout(() => {
      console.warn(`Transcript still waiting after 20 seconds: main=${main} renderer=${renderer}`)
    }, 5_000)
  }, 15_000)

  try {
    return await read()
  } finally {
    clearTimeout(probe)
    clearTimeout(report)
  }
}
