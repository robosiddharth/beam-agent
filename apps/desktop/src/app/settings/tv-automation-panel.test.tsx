// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { TVAutomationPanel } from './tv-automation-panel'

const mocks = vi.hoisted(() => ({
  notify: vi.fn(),
  notifyError: vi.fn(),
  getTvCatalog: vi.fn(),
  listTvDevices: vi.fn(),
  discoverTvDevices: vi.fn(),
  pairTvDevice: vi.fn(),
  setActiveTvDevice: vi.fn(),
  removeTvDevice: vi.fn(),
  dispatchTvAction: vi.fn()
}))

vi.mock('@/store/notifications', () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
  notifyError: (...args: unknown[]) => mocks.notifyError(...args)
}))

vi.mock('@/api/tv', () => ({
  getTvCatalog: (...args: unknown[]) => mocks.getTvCatalog(...args),
  listTvDevices: (...args: unknown[]) => mocks.listTvDevices(...args),
  discoverTvDevices: (...args: unknown[]) => mocks.discoverTvDevices(...args),
  pairTvDevice: (...args: unknown[]) => mocks.pairTvDevice(...args),
  setActiveTvDevice: (...args: unknown[]) => mocks.setActiveTvDevice(...args),
  removeTvDevice: (...args: unknown[]) => mocks.removeTvDevice(...args),
  dispatchTvAction: (...args: unknown[]) => mocks.dispatchTvAction(...args)
}))

const SAMPLE_DEVICE = {
  id: 'living_room_oled_c3',
  brand: 'lg_webos' as const,
  name: 'Living Room OLED C3',
  ip: '192.168.1.55',
  room: 'living_room',
  model: 'LG OLED C3',
  is_active: true,
  is_paired: true
}

describe('TVAutomationPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.getTvCatalog.mockResolvedValue({ catalog: [] })
    mocks.listTvDevices.mockResolvedValue({ devices: [SAMPLE_DEVICE], active_id: SAMPLE_DEVICE.id })
    mocks.discoverTvDevices.mockResolvedValue({
      count: 2,
      devices: [
        { id: 'sony_bravia', brand: 'android_tv', name: 'Sony Bravia XR (Bedroom)', ip: '192.168.1.88' },
        { id: 'samsung_frame', brand: 'samsung_tizen', name: 'Samsung The Frame (Office)', ip: '192.168.1.89' }
      ]
    })
    mocks.pairTvDevice.mockResolvedValue({ success: true, device_id: 'living_room_frame' })
    mocks.setActiveTvDevice.mockResolvedValue({ success: true, active_id: SAMPLE_DEVICE.id })
    mocks.removeTvDevice.mockResolvedValue({ success: true, removed_id: SAMPLE_DEVICE.id })
    mocks.dispatchTvAction.mockResolvedValue({
      success: true,
      message: 'Turned ON Living Room OLED C3 via Wake-on-LAN.'
    })
  })

  afterEach(() => {
    cleanup()
  })

  it('renders Zero D-Pad Architecture badge and hydrated registered TV', async () => {
    render(<TVAutomationPanel />)

    expect(screen.getByText('Beam Television Interface Engine (BTIE)')).toBeTruthy()
    expect(screen.getByText('Zero D-Pad Architecture')).toBeTruthy()
    expect(await screen.findByText('Living Room OLED C3')).toBeTruthy()
    expect(screen.getByText('LG Smart TV (OLED / QNED / NanoCell)')).toBeTruthy()
    expect(screen.getByText('Active AI Target')).toBeTruthy()
  })

  it('renders clean empty state when no TVs are paired', async () => {
    mocks.listTvDevices.mockResolvedValue({ devices: [], active_id: null })
    render(<TVAutomationPanel />)

    expect(await screen.findByText('No Smart TVs Connected')).toBeTruthy()
  })

  it('scans local subnet via backend /api/tv/discover and adds discovered TVs', async () => {
    const onConfiguredChange = vi.fn()
    render(<TVAutomationPanel onConfiguredChange={onConfiguredChange} />)
    await screen.findByText('Living Room OLED C3')

    const scanBtn = screen.getByRole('button', { name: /Auto-Detect on Wi-Fi/i })
    fireEvent.click(scanBtn)

    expect(await screen.findByText('Sony Bravia XR (Bedroom)')).toBeTruthy()
    expect(screen.getByText('Samsung The Frame (Office)')).toBeTruthy()
    expect(mocks.discoverTvDevices).toHaveBeenCalledWith(4.0)
    expect(mocks.notify).toHaveBeenCalled()
    expect(onConfiguredChange).toHaveBeenCalled()
  })

  it('navigates Smart TV Catalog and searches for brands', async () => {
    render(<TVAutomationPanel />)
    await screen.findByText('Living Room OLED C3')

    const catalogTabBtn = screen.getByRole('button', { name: /Smart TV Catalog/i })
    fireEvent.click(catalogTabBtn)

    expect(screen.getByText('Samsung Smart TV')).toBeTruthy()
    expect(screen.getByText('Sony Bravia (Google TV / Android TV)')).toBeTruthy()
    expect(screen.getByText('TCL Smart TV (Google TV)')).toBeTruthy()

    const searchInput = screen.getByPlaceholderText(/Search TV brands or models/i)
    fireEvent.change(searchInput, { target: { value: 'Bravia' } })

    expect(screen.getByText('Sony Bravia (Google TV / Android TV)')).toBeTruthy()
  })

  it('completes pairing wizard flow via backend /api/tv/pair', async () => {
    const onConfiguredChange = vi.fn()
    render(<TVAutomationPanel onConfiguredChange={onConfiguredChange} />)
    await screen.findByText('Living Room OLED C3')

    fireEvent.click(screen.getByRole('button', { name: /Connect New TV/i }))
    expect(screen.getByText('Connect Samsung Smart TV')).toBeTruthy()

    fireEvent.change(screen.getByDisplayValue('Samsung Smart TV'), { target: { value: 'Living Room Frame' } })
    fireEvent.change(screen.getByPlaceholderText('192.168.1.100'), { target: { value: '192.168.1.120' } })

    fireEvent.click(screen.getByRole('button', { name: /Next: Initiate Pairing/i }))
    expect(await screen.findByText('Check Your TV Screen')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /Confirm & Complete Pairing/i }))

    expect(await screen.findByText('Pairing Complete & Encrypted!')).toBeTruthy()
    expect(mocks.pairTvDevice).toHaveBeenCalledWith(
      expect.objectContaining({
        device: '192.168.1.120',
        brand: 'samsung_tizen',
        name: 'Living Room Frame'
      })
    )
    expect(mocks.notify).toHaveBeenCalledWith(
      expect.objectContaining({
        title: 'TV Successfully Paired!'
      })
    )
    expect(onConfiguredChange).toHaveBeenCalled()
  })

  it('switches to Instant Intent Test Suite and dispatches real /api/tv/action calls', async () => {
    render(<TVAutomationPanel />)
    await screen.findByText('Living Room OLED C3')

    fireEvent.click(screen.getByRole('button', { name: /Instant Intent Test Suite/i }))

    expect(screen.getByText('Wake-on-LAN Power ON')).toBeTruthy()
    expect(screen.getByText("Play 'Stranger Things'")).toBeTruthy()
    expect(screen.getByText("Play 'Lofi Beats'")).toBeTruthy()
    expect(screen.getByText('Set Volume 30%')).toBeTruthy()
    expect(screen.getByText('Switch Input to HDMI 2')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /Wake/i }))

    await waitFor(() => {
      expect(mocks.dispatchTvAction).toHaveBeenCalledWith({
        action: 'power',
        state: 'on',
        device: 'living_room_oled_c3'
      })
    })
    expect(mocks.notify).toHaveBeenCalledWith(
      expect.objectContaining({
        title: 'Command Dispatched',
        message: expect.stringContaining('Turned ON Living Room OLED C3 via Wake-on-LAN.')
      })
    )
  })
})
