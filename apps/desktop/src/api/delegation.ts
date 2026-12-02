import { capabilityScoped, type ProfileScope } from './client'

export type DelegationMode = 'default' | 'model_map' | 'profile_routes'

export interface DelegationBackendInfo {
  name: string
  label: string
  description: string
  available: boolean
  reason: string
  builtin: boolean
  route_keys?: string[]
}

export interface DelegationModelRoute {
  name: string
  description: string
  provider?: string
  model: string
  base_url?: string
  reasoning_effort?: string
  service_tier?: string
  api_key?: string
  fallback_providers?: unknown[]
  [key: string]: unknown
}

export interface DelegationProfileRoute {
  name: string
  description?: string
}

export interface DelegationModelMap {
  options: DelegationModelRoute[]
  default: null | string
}

export interface DelegationProfileRoutes {
  profiles: DelegationProfileRoute[]
  default: null | string
}

export interface DelegationRouting {
  configured: string
  blocked_reason: null | string
  backends: DelegationBackendInfo[]
  model_map: DelegationModelMap
  profile_routes: DelegationProfileRoutes
  profiles: string[]
}

export function getDelegationRouting(scope?: ProfileScope): Promise<DelegationRouting> {
  return window.beamDesktop.api<DelegationRouting>({ ...capabilityScoped(scope), path: '/api/delegation/routing' })
}

export function selectDelegationBackend(
  backend: string,
  scope?: ProfileScope
): Promise<{ ok: boolean; backend: string }> {
  return window.beamDesktop.api<{ ok: boolean; backend: string }>({
    ...capabilityScoped(scope),
    path: '/api/delegation/backend',
    method: 'PUT',
    body: { backend }
  })
}

export function saveDelegationModelRoutes(
  routes: DelegationModelMap,
  scope?: ProfileScope
): Promise<{ ok: boolean; model_map: DelegationModelMap }> {
  return window.beamDesktop.api<{ ok: boolean; model_map: DelegationModelMap }>({
    ...capabilityScoped(scope),
    path: '/api/delegation/backends/model_map',
    method: 'PUT',
    body: routes
  })
}

export function saveDelegationProfileRoutes(
  routes: DelegationProfileRoutes,
  scope?: ProfileScope
): Promise<{ ok: boolean; profile_routes: DelegationProfileRoutes }> {
  return window.beamDesktop.api<{ ok: boolean; profile_routes: DelegationProfileRoutes }>({
    ...capabilityScoped(scope),
    path: '/api/delegation/backends/profile_routes',
    method: 'PUT',
    body: routes
  })
}
