import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

import { afterEach, describe, expect, it } from 'vitest'

import { COMPOSER_PASTES_DIRNAME, writeComposerPaste } from './composer-paste'

const scratch: string[] = []

afterEach(() => {
  for (const dir of scratch.splice(0)) {
    fs.rmSync(dir, { force: true, recursive: true })
  }
})

describe('writeComposerPaste', () => {
  it('lands the paste directly under <BEAM_HOME>/composer-pastes so the backend admits it', async () => {
    const beamHome = fs.mkdtempSync(path.join(os.tmpdir(), 'beam-home-'))
    scratch.push(beamHome)

    const filePath = await writeComposerPaste(beamHome, 'pasted body')

    expect(path.dirname(filePath)).toBe(path.join(beamHome, COMPOSER_PASTES_DIRNAME))
    expect(fs.readFileSync(filePath, 'utf8')).toBe('pasted body')
  })
})
