import type { RpcMethods } from '@beam/shared'
import { JsonRpcGatewayError } from '@beam/shared'

import type { ProfileScope } from '@/beam'
import { requestGatewayForAgent } from '@/store/gateway'
import type {
  AccountOwner,
  ConnectionAnswer,
  ConnectionOperationStatus,
  ConnectionRespondResult,
  ConnectionWakeResult,
  ConnectorAccountRow,
  ConnectorAccountsRemoveResult,
  ConnectorAccountsResult,
  ConnectorChange,
  ConnectorErrorReason,
  ConnectorPolicyGetResult,
  ConnectorPolicySetResult,
  ConnectorsCatalogResult,
  ConnectorsConnectParams,
  ConnectorsConnectResult,
  ConnectorsListResult,
  ConnectorToolsResult,
  ToolsChange
} from '@/types/connectors-compat'

export type { ConnectorErrorReason }

export class ConnectorRpcError extends Error {
  readonly code: number | undefined
  readonly reason: ConnectorErrorReason | undefined

  constructor(message: string, code?: number, reason?: ConnectorErrorReason) {
    super(message)
    this.name = 'ConnectorRpcError'
    this.code = code
    this.reason = reason
  }
}

interface ConnectorErrorData {
  reason?: ConnectorErrorReason
}

function reasonOf(error: Error): ConnectorErrorReason | undefined {
  if (!(error instanceof JsonRpcGatewayError)) {
    return undefined
  }

  // SAFETY: `error.data` is the gateway's own `error.data` object; an absent or malformed `reason` reads as undefined.
  const data = (error.data ?? {}) as ConnectorErrorData

  return data.reason ?? undefined
}

const asError = (cause: unknown): Error => (cause instanceof Error ? cause : new Error(String(cause)))

export function asConnectorError(cause: unknown): ConnectorRpcError {
  const error = asError(cause)

  if (error instanceof ConnectorRpcError) {
    return error
  }

  const code = error instanceof JsonRpcGatewayError ? error.code : undefined

  return new ConnectorRpcError(error.message, code, reasonOf(error))
}

export function isConnectorReason(cause: unknown, ...reasons: readonly ConnectorErrorReason[]): boolean {
  const error = asError(cause)
  const reason = error instanceof ConnectorRpcError ? error.reason : reasonOf(error)

  return reason !== undefined && reasons.includes(reason)
}

const ACCOUNT_OWNER: AccountOwner = { type: 'account' }

const CONNECTOR_TIMEOUT_MS = 45_000

interface GatewayRoute {
  connectionId: null | string
  profile: string
}

function routeOf(scope: ProfileScope): GatewayRoute {
  if (scope instanceof Object) {
    return {
      connectionId: (scope.connectionId ?? '').trim() || null,
      profile: (scope.profile ?? '').trim()
    }
  }

  return { connectionId: null, profile: (scope ?? '').trim() }
}

type Urgency = 'background' | 'foreground'

type GatewayParams = NonNullable<Parameters<typeof requestGatewayForAgent>[3]>

async function call<M extends keyof RpcMethods>(
  scope: ProfileScope,
  method: M,
  params: RpcMethods[M]['params'],
  urgency: Urgency = 'background'
): Promise<RpcMethods[M]['result']> {
  const { connectionId, profile } = routeOf(scope)

  try {
    // SAFETY: every `RpcMethods[M]['params']` is a generated object type, which is the record the router takes.
    const payload = params as RpcMethods[M]['params'] & GatewayParams

    return await requestGatewayForAgent<RpcMethods[M]['result']>(
      connectionId,
      profile,
      method,
      payload,
      CONNECTOR_TIMEOUT_MS,
      undefined,
      { spawnPriority: urgency }
    )
  } catch (error) {
    throw asConnectorError(error)
  }
}

async function callCompat<TResult>(
  scope: ProfileScope,
  method: string,
  params: Record<string, unknown>,
  urgency: Urgency = 'background'
): Promise<TResult> {
  const { connectionId, profile } = routeOf(scope)

  try {
    return await requestGatewayForAgent<TResult>(
      connectionId,
      profile,
      method,
      params as GatewayParams,
      CONNECTOR_TIMEOUT_MS,
      undefined,
      { spawnPriority: urgency }
    )
  } catch (error) {
    throw asConnectorError(error)
  }
}

export const listConnectors = (scope: ProfileScope) =>
  callCompat<ConnectorsListResult>(scope, 'connectors.list', { owner: ACCOUNT_OWNER })

export const connectorCatalog = (scope: ProfileScope) =>
  callCompat<ConnectorsCatalogResult>(scope, 'connectors.catalog', {})

export const connectorAccounts = (scope: ProfileScope, connector?: string) =>
  callCompat<ConnectorAccountsResult>(scope, 'connectors.accounts', connector === undefined ? {} : { connector })

export const connectorPolicy = (scope: ProfileScope) =>
  callCompat<ConnectorPolicyGetResult>(scope, 'connectors.policy.get', {})

export const connectorTools = (scope: ProfileScope, slug: string, refresh = false) =>
  callCompat<ConnectorToolsResult>(scope, 'connectors.tools', { refresh, slug })

export const accountOperationStatus = (scope: ProfileScope, opId: string) =>
  callCompat<ConnectionOperationStatus>(scope, 'connectors.operation.status', { op_id: opId, owner: ACCOUNT_OWNER })

export const setConnectorPolicy = (
  scope: ProfileScope,
  change: ConnectorChange | ToolsChange,
  expectedRevision: string
) => callCompat<ConnectorPolicySetResult>(scope, 'connectors.policy.set', { change, expected_revision: expectedRevision }, 'foreground')

export const removeConnectorAccount = (scope: ProfileScope, connectionId: string) =>
  callCompat<ConnectorAccountsRemoveResult>(scope, 'connectors.accounts.remove', { connection_id: connectionId }, 'foreground')

export const renameConnectorAccount = (scope: ProfileScope, connectionId: string, alias: string) =>
  callCompat<ConnectorAccountRow>(scope, 'connectors.accounts.rename', { alias, connection_id: connectionId }, 'foreground')

/** Which account a connect names: `alias` for a named one, `connectionId` to repair an unnamed one. */
export interface ConnectAddress {
  alias?: string
  connectionId?: string
}

export function connectAccountConnectors(
  scope: ProfileScope,
  connectors: readonly string[],
  reconnect = false,
  address: ConnectAddress = {}
) {
  const params: ConnectorsConnectParams = {
    connectors: [...connectors],
    owner: ACCOUNT_OWNER,
    reconnect
  }

  if (address.alias) {
    params.alias = address.alias
  } else if (reconnect && address.connectionId) {
    // An unnamed account has no name to address it by; its id is the only way to repair that one.
    params.connection_id = address.connectionId
  }

  return callCompat<ConnectorsConnectResult>(scope, 'connectors.connect', params as unknown as Record<string, unknown>, 'foreground')
}

export const wakeAccountOperation = (scope: ProfileScope, opId: string) =>
  callCompat<ConnectionWakeResult>(scope, 'connectors.operation.wake', { op_id: opId, owner: ACCOUNT_OWNER }, 'foreground')

export const respondToAccountOperation = (scope: ProfileScope, opId: string, result: ConnectionAnswer) =>
  callCompat<ConnectionRespondResult>(scope, 'connection.respond', { op_id: opId, owner: ACCOUNT_OWNER, result }, 'foreground')

export const setMcpBearerToken = (scope: ProfileScope, name: string, value: string) =>
  call(scope, 'mcp.servers.set_api_key', { name, value }, 'foreground')

export const listMcpServers = (scope: ProfileScope) => call(scope, 'mcp.servers.list', {})

export const mcpServerStatus = (scope: ProfileScope) => call(scope, 'mcp.servers.status', {})
