import { beamApi } from './client'

export interface ComposioStatusResponse {
  authenticated: boolean
  status: 'active' | 'unauthenticated' | 'invalid_key' | 'unverified'
  api_key_masked?: string
  error?: string
}

export interface ComposioLoginSessionResponse {
  success: boolean
  session_id: string
  code?: string
  login_url: string
  expires_at?: string
  error?: string
}

export interface ComposioLoginPollResponse {
  completed: boolean
  status: string
  api_key?: string
  account?: Record<string, unknown>
  error?: string
}

export interface ComposioToolkit {
  slug: string
  name: string
  description: string
  category: string
  icon?: string
  logo_url?: string
  popular?: boolean
  connected?: boolean
}

export interface ComposioToolkitsResponse {
  toolkits: ComposioToolkit[]
  count: number
}

export interface ComposioAccount {
  id: string
  toolkit_slug: string
  toolkit_name: string
  status: string
  user_id?: string
  created_at?: string
  account_name: string
}

export interface ComposioAccountsResponse {
  accounts: ComposioAccount[]
  count: number
}

export interface ComposioConnectResponse {
  success: boolean
  redirect_url?: string
  connection_id?: string
  status?: string
  error?: string
}

/** Check if Composio is authenticated and retrieve connection status */
export function getComposioStatus(): Promise<ComposioStatusResponse> {
  return beamApi<ComposioStatusResponse>({
    path: '/api/composio/status',
    method: 'GET'
  })
}

/** Start a CLI web login session and get the authorization URL */
export function createComposioLoginSession(scope: string = 'user'): Promise<ComposioLoginSessionResponse> {
  return beamApi<ComposioLoginSessionResponse>({
    path: `/api/composio/login/session?scope=${encodeURIComponent(scope)}`,
    method: 'POST'
  })
}

/** Poll whether the user has authorized in browser */
export function pollComposioLoginSession(sessionId: string): Promise<ComposioLoginPollResponse> {
  return beamApi<ComposioLoginPollResponse>({
    path: `/api/composio/login/poll?session_id=${encodeURIComponent(sessionId)}`,
    method: 'GET'
  })
}

/** Manually set a Composio API key */
export function setComposioKey(apiKey: string, orgId?: string): Promise<{ success: boolean }> {
  return beamApi<{ success: boolean }>({
    path: '/api/composio/key',
    method: 'POST',
    body: { api_key: apiKey, org_id: orgId }
  })
}

/** Fetch available Composio toolkits / apps */
export function getComposioToolkits(category?: string, refresh: boolean = false): Promise<ComposioToolkitsResponse> {
  const params = new URLSearchParams()

  if (category && category.toLowerCase() !== 'all') {
    params.set('category', category)
  }

  if (refresh) {
    params.set('refresh', 'true')
  }

  const queryStr = params.toString() ? `?${params.toString()}` : ''

  return beamApi<ComposioToolkitsResponse>({
    path: `/api/composio/toolkits${queryStr}`,
    method: 'GET'
  })
}

/** Fetch user's active connected accounts */
export function getComposioAccounts(): Promise<ComposioAccountsResponse> {
  return beamApi<ComposioAccountsResponse>({
    path: '/api/composio/accounts',
    method: 'GET'
  })
}

/** Initiate an OAuth authorization flow for an app (e.g. slack, github, gmail) */
export function connectComposioToolkit(toolkit: string, userId: string = 'default'): Promise<ComposioConnectResponse> {
  return beamApi<ComposioConnectResponse>({
    path: '/api/composio/connect',
    method: 'POST',
    body: { toolkit, user_id: userId }
  })
}

/** Disconnect and remove an integrated app account */
export function disconnectComposioAccount(connectionId: string): Promise<{ success: boolean }> {
  return beamApi<{ success: boolean }>({
    path: `/api/composio/accounts/${encodeURIComponent(connectionId)}`,
    method: 'DELETE'
  })
}
