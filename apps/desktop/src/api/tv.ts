import { capabilityScoped, type ProfileScope } from './client'

export type TvBrandProtocol = 'lg_webos' | 'samsung_tizen' | 'android_tv' | 'roku' | 'vizio'

export interface TvCatalogEntryDto {
  id: string
  brand_name: string
  display_title: string
  os_protocol: TvBrandProtocol
  os_display_name: string
  pairing_type: 'pin' | 'screen_prompt' | 'instant'
  pairing_instructions: string
  default_port?: number
  popular_models: string[]
  keywords: string[]
  badge_color: string
}

export interface TvDeviceDto {
  id: string
  brand: TvBrandProtocol
  name: string
  ip: string
  mac?: string | null
  room?: string | null
  model?: string | null
  is_active?: boolean
  is_paired?: boolean
}

export interface TvStatusResponse {
  engine: string
  active_device: TvDeviceDto | null
  paired_devices_count: number
  zero_dpad: boolean
}

export interface TvCatalogResponse {
  catalog: TvCatalogEntryDto[]
}

export interface TvDevicesResponse {
  devices: TvDeviceDto[]
  active_id: string | null
}

export interface TvDiscoverResponse {
  count: number
  devices: TvDeviceDto[]
}

export interface TvPairPayload {
  device: string
  pin?: string
  brand?: string
  name?: string
  room?: string
}

export interface TvActionPayload {
  action: 'power' | 'play' | 'search' | 'volume' | 'input' | 'status'
  device?: string
  state?: 'on' | 'off'
  title_or_link?: string
  app?: string
  query?: string
  level?: number
  source?: string
}

export interface TvActionResponse {
  success: boolean
  message?: string
  device_id?: string
  device?: TvDeviceDto
  data?: Record<string, unknown>
}

export function getTvStatus(profile?: ProfileScope): Promise<TvStatusResponse> {
  return window.beamDesktop.api<TvStatusResponse>({
    ...capabilityScoped(profile),
    path: '/api/tv/status'
  })
}

export function getTvCatalog(profile?: ProfileScope): Promise<TvCatalogResponse> {
  return window.beamDesktop.api<TvCatalogResponse>({
    ...capabilityScoped(profile),
    path: '/api/tv/catalog'
  })
}

export function listTvDevices(profile?: ProfileScope): Promise<TvDevicesResponse> {
  return window.beamDesktop.api<TvDevicesResponse>({
    ...capabilityScoped(profile),
    path: '/api/tv/devices'
  })
}

export function discoverTvDevices(timeout = 4.0, profile?: ProfileScope): Promise<TvDiscoverResponse> {
  return window.beamDesktop.api<TvDiscoverResponse>({
    ...capabilityScoped(profile),
    path: `/api/tv/discover?timeout=${encodeURIComponent(String(timeout))}`,
    method: 'POST'
  })
}

export function pairTvDevice(payload: TvPairPayload, profile?: ProfileScope): Promise<TvActionResponse> {
  return window.beamDesktop.api<TvActionResponse>({
    ...capabilityScoped(profile),
    path: '/api/tv/pair',
    method: 'POST',
    body: payload
  })
}

export function setActiveTvDevice(
  deviceId: string,
  profile?: ProfileScope
): Promise<{ success: boolean; active_id: string }> {
  return window.beamDesktop.api<{ success: boolean; active_id: string }>({
    ...capabilityScoped(profile),
    path: '/api/tv/devices/active',
    method: 'POST',
    body: { device_id: deviceId }
  })
}

export function removeTvDevice(
  deviceId: string,
  profile?: ProfileScope
): Promise<{ success: boolean; removed_id: string }> {
  return window.beamDesktop.api<{ success: boolean; removed_id: string }>({
    ...capabilityScoped(profile),
    path: `/api/tv/devices/${encodeURIComponent(deviceId)}`,
    method: 'DELETE'
  })
}

export function dispatchTvAction(payload: TvActionPayload, profile?: ProfileScope): Promise<TvActionResponse> {
  return window.beamDesktop.api<TvActionResponse>({
    ...capabilityScoped(profile),
    path: '/api/tv/action',
    method: 'POST',
    body: payload
  })
}
