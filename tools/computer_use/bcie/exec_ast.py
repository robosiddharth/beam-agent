"""Secure AST Parser and Validator for `computer_exec` scripts.

Converts restricted Python scripting statements directly into typed BeamAction IR
objects. Enforces strict AST security: NO imports, NO dunder reflection, NO
unrestricted builtins, NO arbitrary filesystem or subprocess access.
"""

from __future__ import annotations

import ast
from typing import Any, Dict, List, Optional, Set, Tuple

from tools.computer_use.bcie.action_ir import ActionPostcondition, ActionPrecondition, BeamAction, RiskLevel


class SecurityValidationError(Exception):
    """Raised when an exec script violates AST security rules."""


# Forbidden builtin function names
_FORBIDDEN_BUILTINS: set[str] = {
    "open", "eval", "exec", "compile", "__import__", "getattr", "setattr",
    "delattr", "globals", "locals", "vars", "breakpoint", "exit", "quit",
    "input", "memoryview", "classmethod", "staticmethod", "super",
}

# Allowed root variable names
_ALLOWED_ROOT_NAMES: set[str] = {"computer", "range", "len", "str", "int", "float", "bool", "True", "False", "None"}

# Maximum script statements and loop iterations allowed
MAX_STATEMENTS = 50
MAX_LOOP_ITERATIONS = 20
MAX_AST_DEPTH = 10


class SafeScriptValidator(ast.NodeVisitor):
    """Walks the AST and ensures strictly safe execution semantics."""

    def __init__(self) -> None:
        self.statement_count = 0
        self.depth = 0

    def generic_visit(self, node: ast.AST) -> None:
        self.depth += 1
        if self.depth > MAX_AST_DEPTH:
            raise SecurityValidationError(f"Script exceeds maximum AST nesting depth of {MAX_AST_DEPTH}.")
        try:
            super().generic_visit(node)
        finally:
            self.depth -= 1

    def visit_Import(self, node: ast.Import) -> None:
        raise SecurityValidationError("`import` statements are strictly forbidden in computer_exec.")

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        raise SecurityValidationError("`from ... import` statements are strictly forbidden in computer_exec.")

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr.startswith("_"):
            raise SecurityValidationError(f"Dunder and private attribute access ('{node.attr}') is strictly forbidden.")
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id in _FORBIDDEN_BUILTINS:
            raise SecurityValidationError(f"Access to builtin '{node.id}' is strictly forbidden.")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        # Check if calling a forbidden function directly
        if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_BUILTINS:
            raise SecurityValidationError(f"Calling builtin '{node.func.id}' is forbidden.")
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> None:
        # Check bounded range
        if isinstance(node.iter, ast.Call) and isinstance(node.iter.func, ast.Name) and node.iter.func.id == "range":
            if node.iter.args and isinstance(node.iter.args[0], ast.Constant) and isinstance(node.iter.args[0].value, int):
                if node.iter.args[0].value > MAX_LOOP_ITERATIONS:
                    raise SecurityValidationError(f"Loop range exceeds maximum iterations ({MAX_LOOP_ITERATIONS}).")
        else:
            raise SecurityValidationError("For loops must use bounded integer ranges, e.g. `for i in range(5)`.")
        self.generic_visit(node)

    def visit_While(self, node: ast.While) -> None:
        raise SecurityValidationError("Unbounded `while` loops are forbidden. Use bounded `for` or `computer.wait_until`.")

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        raise SecurityValidationError("Function definitions (`def`) are forbidden in bounded computer_exec scripts.")

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        raise SecurityValidationError("Class definitions are forbidden in computer_exec scripts.")

    def visit_Try(self, node: ast.Try) -> None:
        raise SecurityValidationError("`try...except` blocks are forbidden; error handling is managed by the engine.")


def _extract_constant(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_extract_constant(elt) for elt in node.elts]
    if isinstance(node, ast.Dict):
        return {
            _extract_constant(k): _extract_constant(v)
            for k, v in zip(node.keys, node.values)
            if k is not None
        }
    return None


def parse_and_validate_exec_script(
    code: str,
    session_id: str = "",
    epoch: int = 0,
    task_id: str = "",
) -> list[BeamAction]:
    """Parse restricted Python code into a verified list of BeamAction IR objects.

    Does NOT execute arbitrary Python. Translates AST statements targeting the
    `computer` API into typed, validated BeamAction objects for the engine.
    """
    raw_code = (code or "").strip()
    if not raw_code:
        return []

    try:
        tree = ast.parse(raw_code, mode="exec")
    except SyntaxError as exc:
        raise SecurityValidationError(f"Invalid script syntax: {exc}") from exc

    # 1. Run security validator
    validator = SafeScriptValidator()
    validator.visit(tree)

    # 2. Translate top-level expression statements into BeamActions
    actions: list[BeamAction] = []

    for stmt in tree.body:
        if not isinstance(stmt, ast.Expr):
            # Allow assignments of constants or simple element variables if needed in future
            continue

        expr = stmt.value
        action = _ast_call_to_action(expr, session_id=session_id, epoch=epoch, task_id=task_id)
        if action:
            actions.append(action)

    if len(actions) > MAX_STATEMENTS:
        raise SecurityValidationError(f"Script produced {len(actions)} actions, exceeding limit of {MAX_STATEMENTS}.")

    return actions


def _ast_call_to_action(
    node: ast.AST,
    session_id: str,
    epoch: int,
    task_id: str,
) -> Optional[BeamAction]:
    """Convert an AST Call expression (like computer.click(...) or computer.find(...).click()) into a BeamAction."""
    if not isinstance(node, ast.Call):
        return None

    # Case A: Method chained call, e.g. computer.find(role="button", name="Save").click()
    if isinstance(node.func, ast.Attribute):
        method_name = node.func.attr
        callee = node.func.value

        # Pattern: computer.find(...).click()
        if isinstance(callee, ast.Call) and isinstance(callee.func, ast.Attribute):
            inner_method = callee.func.attr
            if inner_method == "find":
                target = _extract_kwargs(callee)
                args = _extract_kwargs(node)
                op = method_name.lower()
                return _build_typed_action(op, target=target, args=args, session_id=session_id, epoch=epoch, task_id=task_id)

        # Pattern: computer.click(...) or computer.type_into(...) or computer.wait(...)
        if isinstance(callee, ast.Name) and callee.id == "computer":
            args = _extract_kwargs(node)
            target = {}
            op = method_name.lower()

            if op == "click":
                if "x" in args and "y" in args:
                    target["coordinates"] = [int(args.pop("x")), int(args.pop("y"))]
                elif "coordinate" in args:
                    target["coordinates"] = list(args.pop("coordinate"))
                elif "coordinates" in args:
                    target["coordinates"] = list(args.pop("coordinates"))
            elif op == "type_into" or op == "type":
                op = "type"
                if "role" in args or "name" in args or "label" in args:
                    target = {k: args.pop(k) for k in ("role", "name", "label", "app") if k in args}
            elif op in {"find", "observe"}:
                op = "screenshot"

            return _build_typed_action(op, target=target, args=args, session_id=session_id, epoch=epoch, task_id=task_id)

    return None


def _extract_kwargs(call_node: ast.Call) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    for kw in call_node.keywords:
        if kw.arg:
            val = _extract_constant(kw.value)
            if val is not None:
                kwargs[kw.arg] = val
    # Extract positional constants
    for i, arg_node in enumerate(call_node.args):
        val = _extract_constant(arg_node)
        if val is not None:
            kwargs[f"arg_{i}"] = val
    return kwargs


def _build_typed_action(
    op: str,
    target: dict[str, Any],
    args: dict[str, Any],
    session_id: str,
    epoch: int,
    task_id: str,
) -> BeamAction:
    destructive = op in {"click", "double_click", "type", "press_hotkey", "drag"}
    risk = RiskLevel.DESTRUCTIVE if destructive else RiskLevel.LOW
    posts = [ActionPostcondition(check_type="state_changed")] if destructive else []

    return BeamAction(
        action_id=f"act_{uuid_hex()}",
        task_id=task_id,
        session_id=session_id,
        epoch=epoch,
        operation=op,
        target=target,
        arguments=args,
        preconditions=[],
        postconditions=posts,
        risk_level=risk,
    )


def uuid_hex() -> str:
    import uuid
    return uuid.uuid4().hex[:12]
