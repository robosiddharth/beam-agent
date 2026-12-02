import assert from 'node:assert/strict'

import { test } from 'vitest'

import { hasWindowsPathPrefix, isExternalVenvHolder, isBeamOwnedVenvDaemon } from './venv-holder-select'

const SCRIPTS = 'C:\\Beam\\venv\\Scripts'
const BEAM_SCRIPTS = 'C:\\Beam\\venv\\Scripts'

test('matches the hindsight daemon shim (exe under venv Scripts + hindsight cmdline)', () => {
  assert.equal(
    isBeamOwnedVenvDaemon(
      'C:\\Beam\\venv\\Scripts\\pythonw.exe',
      'C:\\Beam\\venv\\Scripts\\pythonw.exe -m hindsight_api.main --daemon --idle-timeout 300 --port 9177',
      SCRIPTS
    ),
    true
  )
})

test('Windows path prefix match is ordinal case-insensitive', () => {
  assert.equal(
    isBeamOwnedVenvDaemon(
      'c:\\beam\\venv\\scripts\\python.exe',
      'python.exe -m hindsight_api.main --daemon',
      'C:\\Beam\\venv\\Scripts'
    ),
    true
  )
})

test('excludes external venv holders that are not the hindsight daemon', () => {
  // a user terminal running the beam CLI from the venv — must NOT be killed
  assert.equal(isBeamOwnedVenvDaemon('C:\\Beam\\venv\\Scripts\\beam.exe', 'beam chat -q "hi"', SCRIPTS), false)
  // an unrelated python script using the venv interpreter
  assert.equal(
    isBeamOwnedVenvDaemon('C:\\Beam\\venv\\Scripts\\python.exe', 'python C:\\tools\\import.py', SCRIPTS),
    false
  )
})

test('excludes exes outside the venv even when the cmdline mentions hindsight', () => {
  assert.equal(
    isBeamOwnedVenvDaemon('C:\\Other\\pythonw.exe', 'pythonw -m hindsight_api.main --daemon', SCRIPTS),
    false
  )
})

test('prefix boundary: sibling dirs (ScriptsX) do not match', () => {
  assert.equal(hasWindowsPathPrefix('C:\\Beam\\venv\\ScriptsX\\python.exe', SCRIPTS), false)
  assert.equal(hasWindowsPathPrefix('C:\\Beam\\venv\\Scripts\\python.exe', SCRIPTS), true)
})

test('null/undefined fields never match', () => {
  assert.equal(isBeamOwnedVenvDaemon(null, 'x', SCRIPTS), false)
  assert.equal(isBeamOwnedVenvDaemon('C:\\Beam\\venv\\Scripts\\pythonw.exe', null, SCRIPTS), false)
  assert.equal(isBeamOwnedVenvDaemon(undefined, undefined, SCRIPTS), false)
})

// --- isExternalVenvHolder (#62311) ------------------------------------------

test('matches the autostart gateway shim (beam.exe under venv Scripts)', () => {
  assert.equal(
    isExternalVenvHolder(
      'C:\\Beam\\venv\\Scripts\\beam.exe',
      '"C:\\Beam\\venv\\Scripts\\beam.exe" gateway run --external-supervisor',
      SCRIPTS
    ),
    true
  )
})

test('matches the dashboard scheduled task (python -m beam_cli / -m beam)', () => {
  assert.equal(
    isExternalVenvHolder(
      'C:\\Beam\\venv\\Scripts\\python.exe',
      '"C:\\Beam\\venv\\Scripts\\python.exe" -m beam_cli.main dashboard',
      SCRIPTS
    ),
    true
  )
  assert.equal(
    isExternalVenvHolder('C:\\Beam\\venv\\Scripts\\pythonw.exe', 'pythonw.exe -m beam serve', SCRIPTS),
    true
  )
})

test('matches the rebranded launcher and engine module (beam)', () => {
  assert.equal(
    isExternalVenvHolder(
      'C:\\Beam\\venv\\Scripts\\beam.exe',
      '"C:\\Beam\\venv\\Scripts\\beam.exe" gateway run --external-supervisor',
      BEAM_SCRIPTS
    ),
    true
  )
  assert.equal(
    isExternalVenvHolder(
      'C:\\Beam\\venv\\Scripts\\python.exe',
      '"C:\\Beam\\venv\\Scripts\\python.exe" -m beam_cli.main dashboard',
      BEAM_SCRIPTS
    ),
    true
  )
  assert.equal(
    isExternalVenvHolder('C:\\Beam\\venv\\Scripts\\pythonw.exe', 'pythonw.exe -m beam serve', BEAM_SCRIPTS),
    true
  )
})

test('never matches an unrelated process that merely borrows the venv interpreter', () => {
  // a user's own script running on the venv python — NOT Beam, must NOT be killed
  assert.equal(
    isExternalVenvHolder('C:\\Beam\\venv\\Scripts\\python.exe', 'python C:\\tools\\import.py', SCRIPTS),
    false
  )
  // hindsight daemon is selected by isBeamOwnedVenvDaemon, not here
  assert.equal(
    isExternalVenvHolder('C:\\Beam\\venv\\Scripts\\pythonw.exe', 'pythonw -m hindsight_api.main --daemon', SCRIPTS),
    false
  )
})

test('never matches a process outside the venv, even with beam in the cmdline', () => {
  // an editor / shell whose command line mentions the install root (#62445 regression guard)
  assert.equal(
    isExternalVenvHolder('C:\\Windows\\System32\\cmd.exe', 'cmd /c cd C:\\Beam\\venv\\Scripts && dir', SCRIPTS),
    false
  )
  assert.equal(isExternalVenvHolder('C:\\Other\\beam.exe', 'beam gateway run', SCRIPTS), false)
})

test('sibling-dir and boundary safety for the external selector', () => {
  assert.equal(isExternalVenvHolder('C:\\Beam\\venv\\ScriptsX\\beam.exe', 'beam gateway run', SCRIPTS), false)
  assert.equal(isExternalVenvHolder(null, 'beam gateway run', SCRIPTS), false)
  assert.equal(isExternalVenvHolder('C:\\Beam\\venv\\Scripts\\beam.exe', null, SCRIPTS), false)
})
