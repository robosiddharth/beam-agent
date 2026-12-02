import { describe, expect, it } from 'vitest'

import { shortVersion } from './version-label'

describe('shortVersion', () => {
  it('keeps the distance past the release and drops the commit', (): void => {
    expect(shortVersion('0.21.5+1913.gf83a9e9')).toBe('0.21.5+1913')
    expect(shortVersion('v0.21.5+1913.gf83a9e9.dirty')).toBe('0.21.5+1913')
    expect(shortVersion('0.21.5+1913')).toBe('0.21.5+1913')
    expect(shortVersion('0.21.5')).toBe('0.21.5')
    expect(shortVersion('v0.1.0-alpha.dirty')).toBe('0.1.0-alpha')
    expect(shortVersion('0.1.0.dirty')).toBe('0.1.0')
    expect(shortVersion('v0.1.0+git.f83a9e9')).toBe('0.1.0')
  })

  it('names nothing for an untagged checkout build marker', (): void => {
    // appVersion is the raw `git.<sha>` marker for a local, untagged build
    // (`electron/app-version.ts`). It identifies no release, so a label must
    // not become `vgit.435d268`; callers fall back to the commit or hide.
    expect(shortVersion('git.435d268')).toBe('')
    expect(shortVersion('git.435d268.dirty')).toBe('')
    expect(shortVersion('+git.435d268')).toBe('')
    expect(shortVersion('GIT.435D268')).toBe('')
  })
})
