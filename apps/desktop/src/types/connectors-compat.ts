import type { CatalogAppState, CatalogTier } from '@beam/shared'

export interface CatalogApproved {
  force: boolean
  enable: boolean
  ref?: string | null
}
/** An MCP server an installed plugin brought that did not connect, with the raw reason. */

export interface CatalogScan {
  status: CatalogScanStatus
  summary: string
}

export type CatalogScanStatus = 'passed' | 'warnings' | 'failed'
/** The desktop app a catalog plugin drives, from its ``beam_platform`` declaration. */

export interface CatalogServerError {
  name: string
  error: string
}

export interface ConnectionAnswer {
  targets?: ConnectionAnswerTarget[]
  settled_by?: ConnectionSettleReason | null
}
/** One row's answer from the card. ``env`` carries the credential values an install asked for through ``required_env``. */

export interface ConnectionAnswerTarget {
  name: string
  status: ConnectionAnswerStatus
  detail?: string | null
  env?: Record<string, string> | null
}
/** What the card says about one row: ``tools/connectors/mcp.py::apply_answer``. */

export interface ConnectionDisplay {
  suggested: string[]
}
/** ``tool_progress._normalize_todo_state``: the authoritative todo snapshot. */

export type ConnectionActor = 'user' | 'backend_watcher' | 'clock'

export interface ConnectionOperationStatus {
  op_id: string
  seq: number
  deadline_at: number
  settled: boolean
  settled_at?: number | null
  settled_by?: ConnectionSettleReason | null
  targets: ConnectionOperationTarget[]
}
/** ``tools/connectors/contract.py::SettleReason``. */

export interface ConnectionOperationTarget {
  name: string
  kind: ConnectionTargetKind
  action: ConnectionTargetAction
  state: ConnectionTargetState
  resolved?: boolean | null
  detail?: string | null
  instructions?: string | null
  discovery_error?: string | null
  connect_url?: string | null
  connection_id?: string | null
  alias?: string | null
  attempt?: string | null
  required_env?: ConnectionTargetEnvField[] | null
  tools?: string[] | null
  hint?: string | null
  display?: string | null
  description?: string | null
  tier?: CatalogTier | null
  platforms?: string[] | null
  repo?: string | null
  sha?: string | null
  subdir?: string | null
  scan?: CatalogScan | null
  requires_beam?: string | null
  has_desktop_half?: boolean | null
  target_profile?: string | null
  app_state?: CatalogAppState | null
  skill?: string | null
  phase?: InstallPhase | null
  approved?: CatalogApproved | null
  enabled?: boolean | null
  missing_env?: string[] | null
  server_errors?: CatalogServerError[] | null
  already_installed?: boolean | null
}

export interface ConnectionRequestPayload {
  op_id: string
  seq: number
  deadline_at: number
  timeout_seconds: number
  targets: ConnectionOperationTarget[]
  tool_call_id?: string | null
  display?: ConnectionDisplay | null
}
/** ``manage_connections`` action ``display``: the directory card, with these slugs pinned as Suggested. */

export type ConnectionSettleReason = 'all_resolved' | 'continue' | 'deadline' | 'interrupt'
/** ``Target.snapshot``: the link minted up front rides here, never in the model result. ``extra`` keys a leg records (``tools``, ``hint``) are typed here as they appear. */

export type ConnectionTargetAction = 'authorize' | 'connect' | 'enable' | 'install' | 'reconnect'
/** ``tools/connectors/contract.py::TargetState``. */

export interface ConnectionTargetEnvField {
  name: string
  required: boolean
  secret: boolean
  default: string
  prompt?: string | null
}

export type ConnectionTargetKind = 'connector' | 'mcp' | 'plugin' | 'skill'

export type ConnectionTargetState = 'pending' | 'initiated' | 'connected' | 'skipped' | 'failed' | 'expired' | 'not_connected'
/** One credential an MCP install still needs; the card renders a field per entry and sends the values back with the approval. */

export interface ConnectionUpdatePayload {
  op_id: string
  seq: number
  deadline_at: number
  settled: boolean
  settled_at?: number | null
  settled_by?: ConnectionSettleReason | null
  targets: ConnectionOperationTarget[]
  owner: SessionOwner | AccountOwner
  target?: string | null
  from?: ConnectionTargetState | null
  to?: ConnectionTargetState | null
  actor?: ConnectionActor | null
  detail?: string | null
}
/** ``tools/connectors/contract.py::Actor``. */

export interface ConnectorAccountRow {
  connection_id: string
  connector: string
  status: ConnectorAccountStatus
  status_reason?: string | null
  label: string
  alias?: string | null
  active: boolean
  disabled?: boolean
  created_at: string
  updated_at: string
}

export type ConnectorAccountStatus = 'pending' | 'active' | 'failed' | 'expired' | 'revoked' | 'inactive'

export interface ConnectorAccountsRenameParams {
  profile?: string | null
  connection_id: string
  alias: string
}

export interface ConnectorAccountsResult {
  accounts: ConnectorAccountRow[]
}

export interface ConnectorCatalogRow {
  slug: string
  name: string
  description: string
  category: string
  logo_url?: string | null
}

export interface ConnectorPolicyGetResult {
  layers: ConnectorPolicyLayer[]
  effective: ConnectorPolicyEffectiveUnrestricted | ConnectorPolicyEffectiveDenyAll | ConnectorPolicyEffectiveAllow | ConnectorPolicyEffectiveDeny
}

export interface ConnectorPolicyLayer {
  kind: ConnectorPolicyLayerKind
  revision: string
  body: ConnectorPolicyUnrestrictedBody | ConnectorPolicyDenyAllBody | ConnectorPolicyAllowBody | ConnectorPolicyDenyBody
}

export type ConnectorPolicyLayerKind = 'org' | 'role' | 'member'

export interface ConnectorPolicyEffectiveUnrestricted {
  version: 1
  revision: string
  issued_at_ms: number
  mode: 'unrestricted'
}

export interface ConnectorPolicyEffectiveDenyAll {
  version: 1
  revision: string
  issued_at_ms: number
  mode: 'deny-all'
}

export interface ConnectorPolicyEffectiveAllow {
  version: 1
  revision: string
  issued_at_ms: number
  mode: 'allow'
  connectors: string[]
  tools: Record<string, string[]>
  tags?: ConnectorPolicyTags | null
}

export interface ConnectorPolicyEffectiveDeny {
  version: 1
  revision: string
  issued_at_ms: number
  mode: 'deny'
  disabled_connectors: string[]
  tools: Record<string, string[]>
  tags?: ConnectorPolicyTags | null
}

export interface ConnectorPolicyUnrestrictedBody {
  mode: 'unrestricted'
}

export interface ConnectorPolicyDenyAllBody {
  mode: 'deny-all'
}

export interface ConnectorPolicyAllowBody {
  mode: 'allow'
  connectors: string[]
  tools: Record<string, string[]>
  tags?: ConnectorPolicyTags | null
}

export interface ConnectorPolicyDenyBody {
  mode: 'deny'
  disabled_connectors: string[]
  tools: Record<string, string[]>
  tags?: ConnectorPolicyTags | null
}

export interface ConnectorRow {
  connector: string
  enabled: boolean
  connected: boolean
  connection_status: 'pending' | 'active' | 'failed' | 'expired' | 'revoked' | 'inactive' | null
  status_reason: string | null
  gateway_disabled_tools: string[]
}

export interface ConnectorToolRow {
  slug: string
  name: string
  description: string
  facet: ConnectorToolFacet
  hints: string[]
  categories: string[]
  no_auth: boolean
  deprecated: boolean
}

export interface ConnectorToolsResult {
  connector: string
  toolkit_version: string
  etag: string
  fetched_at: number
  source: ConnectorToolsSource
  stale: boolean
  tools: ConnectorToolRow[]
}

export type ConnectorToolsSource = 'cache' | 'network' | 'revalidated'

export interface ConnectorsConnectParams {
  profile?: string | null
  owner: SessionOwner | AccountOwner
  connectors: string[]
  reconnect?: boolean
  alias?: string | null
  connection_id?: string | null
}
/** ``methods_connectors._reissue`` / ``managed._off_desktop_result``: the operation the connect opened; ``status``/``note`` ride along from the tool result. */

export interface ConnectorsConnectResult {
  op_id: string
  seq: number
  deadline_at: number
  settled: boolean
  settled_at?: number | null
  settled_by?: ConnectionSettleReason | null
  targets: ConnectionOperationTarget[]
  status?: 'initiated' | 'settled' | null
  note?: string | null
}

export type InstallPhase = 'downloading' | 'python_packages' | 'loading_tools'
/** The non-secret Advanced choices the user approved on a catalog row; a Try again after the operation settled repeats them. */

export interface AccountOwner {
  type: 'account'
}
/** ``methods_connectors._operation_view``: the operation's full snapshot. */

export interface SessionOwner {
  type: 'session'
  session_id: string
}

export interface ConnectorsListResult {
  available: boolean
  connectors: ConnectorRow[]
}

export interface ConnectorsCatalogResult {
  connectors: ConnectorCatalogRow[]
}

export interface ConnectorPolicySetResult {
  revision: string
  effective: ConnectorPolicyEffectiveUnrestricted | ConnectorPolicyEffectiveDenyAll | ConnectorPolicyEffectiveAllow | ConnectorPolicyEffectiveDeny
}
/** ``tools/bot_desktop/runtime.py::DesktopStatus`` plus the lease and the profile it speaks for. */

export interface ConnectorAccountsRemoveResult {
  connection_id: string
  connector: string
  status: 'removed'
}

export interface ConnectionWakeResult {
  status: 'ok'
}

export interface ConnectionRespondResult {
  status: 'ok'
  settled: boolean
}

export interface ConnectorChange {
  type: 'connector'
  connector: string
  enabled: boolean
}

export type ConnectorErrorReason = 'INVALID_PARAMS' | 'NOT_OWNER' | 'UNSUPPORTED_RUNTIME' | 'CONNECTOR_REQUEST_FAILED' | 'INVALID_CONNECTOR_RESPONSE' | 'UNKNOWN_TARGET' | 'LINK_STILL_VALID' | 'REISSUE_REFUSED' | 'UNKNOWN_OPERATION' | 'INVALID_ANSWER' | 'NEEDS_BEAM_AUTH' | 'CONNECTOR_NOT_FOUND' | 'TOOLS_UNAVAILABLE' | 'CONNECTORS_UNAVAILABLE' | 'CATALOG_UNAVAILABLE' | 'ACCOUNTS_UNAVAILABLE' | 'CONNECTION_NOT_FOUND' | 'POLICY_UNAVAILABLE' | 'POLICY_CONFLICT' | 'FORBIDDEN_SCOPE' | 'ORG_REQUIRED' | 'ORG_ACCESS_DENIED' | 'INVALID_POLICY' | 'ALIAS_TAKEN'

// ── Client→server methods ──

export interface ToolsChange {
  type: 'tools'
  connector: string
  disabled_tools: string[]
}

export type ConnectionAnswerStatus = 'approved' | 'skipped'

export interface ConnectorPolicyTags {
  enable?: string[] | null
  disable?: string[] | null
}

export type ConnectorToolFacet = 'read' | 'write' | 'destructive' | 'unclassified'
