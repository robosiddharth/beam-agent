"""
Beam Universal DSL (Action Protocol)
Defines typed execution schemas for the Deterministic Execution Hierarchy:
Filesystem > Terminal > API > UIA > DOM > OCR > Vision > LLM
"""

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ExecutionRoute(str, Enum):
    FILESYSTEM = "filesystem"
    TERMINAL = "terminal"
    API = "api"
    UIA = "uia"
    DOM = "dom"
    OCR = "ocr"
    VISION = "vision"
    MODEL = "model"


class RiskLevel(str, Enum):
    SAFE = "safe"
    REVIEW = "review"
    SENSITIVE = "sensitive"


class StateAssertionKind(str, Enum):
    FILE_EXISTS = "file_exists"
    FILE_HASH = "file_hash"
    FILE_CONTAINS = "file_contains"
    EXIT_CODE = "exit_code"
    DOM_NODE = "dom_node"
    DOM_TEXT = "dom_text"
    UIA_ELEMENT = "uia_element"
    PROCESS_RUNNING = "process_running"


class StateAssertion(BaseModel):
    kind: StateAssertionKind
    target: str
    expected: Optional[Any] = None
    negate: bool = False


class ActionOperation(str, Enum):
    READ = "read"
    WRITE = "write"
    MOVE = "move"
    DELETE = "delete"
    EXEC = "exec"
    CLICK = "click"
    FILL = "fill"
    SELECT = "select"
    KEY = "key"
    SCROLL = "scroll"
    NAVIGATE = "navigate"
    FOCUS = "focus"
    WAIT_FOR = "wait_for"


class UniversalAction(BaseModel):
    target: str
    operation: ActionOperation
    parameters: Dict[str, Any] = Field(default_factory=dict)


class UniversalStep(BaseModel):
    id: str
    goal: str
    route: ExecutionRoute
    risk: RiskLevel = RiskLevel.SAFE
    pre_conditions: List[StateAssertion] = Field(default_factory=list)
    action: UniversalAction
    post_conditions: List[StateAssertion] = Field(default_factory=list)
    reversal_action: Optional[UniversalAction] = None
    timeout_ms: int = 30000
    batched_with_next: bool = False


class CostEstimate(BaseModel):
    estimated_tokens: int = 0
    estimated_latency_ms: int = 0


class ExecutionPlan(BaseModel):
    id: str
    goal: str
    steps: List[UniversalStep] = Field(default_factory=list)
    created_at: int
    cost_estimate: CostEstimate = Field(default_factory=CostEstimate)


class StepExecutionResult(BaseModel):
    step_id: str
    success: bool
    route: ExecutionRoute
    duration_ms: int = 0
    tokens_used: int = 0
    output: Optional[Any] = None
    error: Optional[str] = None
    verified: bool = False
    reversal_recorded: bool = False
