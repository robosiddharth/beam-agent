import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { $remoteOverrideDialogProfile, openRemoteOverrideDialog } from '@/store/profile-remote-override'

import { ProfileRemoteOverrideDialog } from './profile-remote-override-dialog'

const getConnectionConfig = vi.fn()
const applyConnectionConfig = vi.fn()
const list = vi.fn()

const localScope = {
  envOverride: false,
  mode: 'local',
  profile: 'work',
  remoteAuthMode: 'token',
  remoteOauthConnected: false,
  remoteTokenPlainText: false,
  remoteTokenPreview: null,
  remoteTokenSet: false,
  remoteUrl: '',
  secureTokenStorage: true,
  sshHost: '',
  sshKeyPath: '',
  sshPort: null,
  sshRemoteBeamPath: '',
  sshRemoteProfile: '',
  sshUser: ''
}

const emptyRegistry = { connections: [], primary: 'local', secureTokenStorage: true, version: 2 }

beforeEach(() => {
  getConnectionConfig.mockResolvedValue(localScope)
  applyConnectionConfig.mockResolvedValue({ ...localScope, mode: 'ssh', sshHost: 'box.example.com' })
  list.mockResolvedValue(emptyRegistry)
  Object.defineProperty(window, 'beamDesktop', {
    configurable: true,
    value: { applyConnectionConfig, connections: { list }, getConnectionConfig }
  })
  $remoteOverrideDialogProfile.set(null)
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

async function openDialog(profile = 'work') {
  render(<ProfileRemoteOverrideDialog profileNames={[profile]} />)
  openRemoteOverrideDialog(profile)
  await waitFor(() => expect(getConnectionConfig).toHaveBeenCalledWith(profile))
  await screen.findByLabelText(/^(SSH host|Host)$/i)
}

describe('ProfileRemoteOverrideDialog', () => {
  it('walks the first-time connect through the risk confirmation before writing', async () => {
    await openDialog()

    fireEvent.change(screen.getByLabelText(/^(SSH host|Host)$/i), { target: { value: 'ops@box.example.com:2222' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }))

    expect(applyConnectionConfig).not.toHaveBeenCalled()
    expect(screen.getByText('Connect this profile to a remote host?')).toBeTruthy()
    expect(screen.getByText(/Only connect to a host you trust/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Connect' }))

    await waitFor(() =>
      expect(applyConnectionConfig).toHaveBeenCalledWith({
        mode: 'ssh',
        profile: 'work',
        sshHost: 'ops@box.example.com:2222',
        sshKeyPath: undefined,
        sshRemoteProfile: undefined
      })
    )
    await waitFor(() => expect($remoteOverrideDialogProfile.get()).toBeNull())
  })

  it('skips confirmation when editing an existing SSH override', async () => {
    getConnectionConfig.mockResolvedValue({
      ...localScope,
      mode: 'ssh',
      sshHost: 'box.example.com'
    })
    await openDialog()

    fireEvent.change(screen.getByLabelText(/^(SSH host|Host)$/i), { target: { value: 'newbox.example.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }))

    await waitFor(() =>
      expect(applyConnectionConfig).toHaveBeenCalledWith(
        expect.objectContaining({ mode: 'ssh', profile: 'work', sshHost: 'newbox.example.com' })
      )
    )
  })

  it('offers removal for an overridden profile and clears via mode local', async () => {
    getConnectionConfig.mockResolvedValue({
      ...localScope,
      mode: 'ssh',
      sshHost: 'box.example.com'
    })
    applyConnectionConfig.mockResolvedValue(localScope)
    await openDialog()

    fireEvent.click(screen.getByRole('button', { name: 'Remove remote connection' }))

    await waitFor(() => expect(applyConnectionConfig).toHaveBeenCalledWith({ mode: 'local', profile: 'work' }))
    await waitFor(() => expect($remoteOverrideDialogProfile.get()).toBeNull())
  })

  it('warns when the profile name collides with a registered gateway', async () => {
    list.mockResolvedValue({
      ...emptyRegistry,
      connections: [{ id: 'abc123', kind: 'ssh', label: 'Work', host: 'box.example.com' }]
    })
    await openDialog('work')

    await screen.findByText(/A gateway named “Work” already exists in Settings/)
  })

  it('keeps the dialog open and shows the error when the write fails', async () => {
    getConnectionConfig.mockResolvedValue({
      ...localScope,
      mode: 'ssh',
      sshHost: 'box.example.com'
    })
    applyConnectionConfig.mockRejectedValue(new Error('SSH host is required.'))
    await openDialog()

    fireEvent.click(screen.getByRole('button', { name: 'Connect' }))

    await screen.findByText('SSH host is required.')
    expect($remoteOverrideDialogProfile.get()).toBe('work')
  })
})
