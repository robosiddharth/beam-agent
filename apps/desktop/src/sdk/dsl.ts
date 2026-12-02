/**
 * Beam Universal DSL (Action Protocol)
 * Separates high-level goal intent from low-level execution mechanics across:
 * Filesystem > Terminal > Native API > Windows UIA > Browser DOM > Vision > LLM
 */

export type ExecutionRoute =
  | 'filesystem'
  | 'terminal'
  | 'api'
  | 'uia'
  | 'dom'
  | 'ocr'
  | 'vision'
  | 'model'

export type RiskLevel = 'safe' | 'review' | 'sensitive'

export type StateAssertionKind =
  | 'file_exists'
  | 'file_hash'
  | 'file_contains'
  | 'exit_code'
  | 'dom_node'
  | 'dom_text'
  | 'uia_element'
  | 'process_running'

export interface StateAssertion {
  kind: StateAssertionKind
  target: string
  expected?: unknown
  negate?: boolean
}

export type ActionOperation =
  | 'read'
  | 'write'
  | 'move'
  | 'delete'
  | 'exec'
  | 'click'
  | 'fill'
  | 'select'
  | 'key'
  | 'scroll'
  | 'navigate'
  | 'focus'
  | 'wait_for'

export interface UniversalAction {
  target: string
  operation: ActionOperation
  parameters?: Record<string, unknown>
}

export interface UniversalStep {
  id: string
  goal: string
  route: ExecutionRoute
  risk: RiskLevel
  preConditions?: StateAssertion[]
  action: UniversalAction
  postConditions?: StateAssertion[]
  reversalAction?: UniversalAction
  timeoutMs?: number
  batchedWithNext?: boolean
}

export interface ExecutionPlan {
  id: string
  goal: string
  steps: UniversalStep[]
  createdAt: number
  costEstimate: {
    estimatedTokens: number
    estimatedLatencyMs: number
  }
}

export interface StepExecutionResult {
  stepId: string
  success: boolean
  route: ExecutionRoute
  durationMs: number
  tokensUsed: number
  output?: unknown
  error?: string
  verified: boolean
  reversalRecorded: boolean
}
