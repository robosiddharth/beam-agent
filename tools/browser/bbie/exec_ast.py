"""Secure AST Parser and Validator for bounded `browser_exec` scripts.

Converts restricted Python scripting statements directly into typed BrowserAction IR
objects. Enforces strict AST security: NO imports, NO dunder reflection, NO
unrestricted builtins, NO arbitrary filesystem or subprocess access.
"""

from __future__ import annotations

import ast
from typing import Any, Dict, List, Optional, Set, Tuple

from tools.browser.bbie.action_ir import (
    AdaptiveActionRouter,
    BrowserAction,
    BrowserCommandType,
    BrowserRiskLevel,
)


class SecurityValidationError(Exception):
    """Raised when an exec script violates AST security rules."""


# Forbidden builtin function names
_FORBIDDEN_BUILTINS: set[str] = {
    "open", "eval", "exec", "compile", "__import__", "getattr", "setattr",
    "delattr", "globals", "locals", "vars", "breakpoint", "exit", "quit",
    "input", "memoryview", "classmethod", "staticmethod", "super",
}

# Maximum script statements and loop iterations allowed
MAX_STATEMENTS = 25
MAX_LOOP_ITERATIONS = 15
MAX_AST_DEPTH = 10


class SafeBrowserScriptValidator(ast.NodeVisitor):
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
        raise SecurityValidationError("`import` statements are strictly forbidden in browser_exec.")

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        raise SecurityValidationError("`from ... import` statements are strictly forbidden in browser_exec.")

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr.startswith("_"):
            raise SecurityValidationError(f"Dunder and private attribute access ('{node.attr}') is strictly forbidden.")
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id in _FORBIDDEN_BUILTINS:
            raise SecurityValidationError(f"Access to builtin '{node.id}' is strictly forbidden.")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_BUILTINS:
            raise SecurityValidationError(f"Calling builtin '{node.func.id}' is forbidden.")
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> None:
        if isinstance(node.iter, ast.Call) and isinstance(node.iter.func, ast.Name) and node.iter.func.id == "range":
            if node.iter.args and isinstance(node.iter.args[0], ast.Constant) and isinstance(node.iter.args[0].value, int):
                if node.iter.args[0].value > MAX_LOOP_ITERATIONS:
                    raise SecurityValidationError(f"Loop range exceeds maximum iterations ({MAX_LOOP_ITERATIONS}).")
        else:
            raise SecurityValidationError("For loops must use bounded integer ranges, e.g. `for i in range(5)`.")
        self.generic_visit(node)

    def visit_While(self, node: ast.While) -> None:
        raise SecurityValidationError("Unbounded `while` loops are forbidden. Use bounded `for` or `page.wait`.")

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        raise SecurityValidationError("Function definitions (`def`) are forbidden in bounded browser_exec scripts.")

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        raise SecurityValidationError("Class definitions (`class`) are forbidden in bounded browser_exec scripts.")

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        raise SecurityValidationError("Async functions are forbidden in browser_exec.")


def parse_and_validate_browser_script(
    code: str,
    task_id: str = "default_task",
    tab_id: str = "tab_1",
) -> list[BrowserAction]:
    """Parse and validate a Python script, translating calls to page.* and browser.* into BrowserActions."""
    raw_code = (code or "").strip()
    if not raw_code:
        return []

    try:
        tree = ast.parse(raw_code, mode="exec")
    except SyntaxError as exc:
        raise SecurityValidationError(f"Invalid script syntax: {exc}") from exc

    # 1. Run security validator
    validator = SafeBrowserScriptValidator()
    validator.visit(tree)

    # 2. Translate statements into BrowserActions
    actions: list[BrowserAction] = []

    for stmt in tree.body:
        if not isinstance(stmt, ast.Expr):
            continue

        expr = stmt.value
        action = _ast_call_to_browser_action(expr, task_id=task_id, tab_id=tab_id)
        if action:
            actions.append(action)

    if len(actions) > MAX_STATEMENTS:
        raise SecurityValidationError(f"Script produced {len(actions)} actions, exceeding limit of {MAX_STATEMENTS}.")

    return actions


def _ast_call_to_browser_action(
    node: ast.AST,
    task_id: str,
    tab_id: str,
) -> Optional[BrowserAction]:
    """Convert an AST Call expression (e.g. page.click(...) or page.find(...).click()) into a BrowserAction."""
    if not isinstance(node, ast.Call):
        return None

    if isinstance(node.func, ast.Attribute):
        method_name = node.func.attr.lower()
        callee = node.func.value

        # Pattern: page.find(role="button", name="Submit").click()
        if isinstance(callee, ast.Call) and isinstance(callee.func, ast.Attribute):
            inner_method = callee.func.attr.lower()
            if inner_method == "find":
                find_kwargs = _extract_kwargs(callee)
                args = _extract_kwargs(node)
                role = find_kwargs.get("role", "")
                name = find_kwargs.get("name") or find_kwargs.get("text", "")
                semantic_locator = f"{role}:{name}" if role and name else (name or role)

                return _build_action(
                    op=method_name,
                    task_id=task_id,
                    tab_id=tab_id,
                    semantic_locator=semantic_locator,
                    params=args,
                )

        # Pattern: page.click(...) or browser.open(...)
        if isinstance(callee, ast.Name) and callee.id in {"page", "browser"}:
            args = _extract_kwargs(node)
            target = args.get("target") or args.get("arg_0") or ""
            target_ref = target if isinstance(target, str) and target.startswith("@") else None
            css_selector = args.get("selector")
            if not css_selector and method_name not in {"open", "goto", "navigate"}:
                if isinstance(target, str) and not target.startswith("@") and ("." in target or "#" in target):
                    css_selector = target
            semantic_locator = args.get("locator")

            return _build_action(
                op=method_name,
                task_id=task_id,
                tab_id=tab_id,
                target_ref=target_ref,
                semantic_locator=semantic_locator,
                css_selector=css_selector,
                params=args,
            )

    return None


def _build_action(
    op: str,
    task_id: str,
    tab_id: str,
    target_ref: Optional[str] = None,
    semantic_locator: Optional[str] = None,
    css_selector: Optional[str] = None,
    params: Optional[dict[str, Any]] = None,
) -> BrowserAction:
    params = params or {}

    command_map = {
        "open": BrowserCommandType.OPEN,
        "goto": BrowserCommandType.OPEN,
        "navigate": BrowserCommandType.OPEN,
        "click": BrowserCommandType.CLICK,
        "type": BrowserCommandType.TYPE,
        "fill": BrowserCommandType.TYPE,
        "scroll": BrowserCommandType.SCROLL,
        "press": BrowserCommandType.PRESS,
        "tab": BrowserCommandType.TAB,
        "switch_tab": BrowserCommandType.TAB,
        "snapshot": BrowserCommandType.SNAPSHOT,
        "wait": BrowserCommandType.WAIT,
        "close": BrowserCommandType.CLOSE,
    }

    cmd = command_map.get(op, BrowserCommandType.CLICK)

    if cmd == BrowserCommandType.OPEN:
        url = params.get("url") or params.get("arg_0") or ""
        params["url"] = str(url)
        css_selector = None
        target_ref = None
    elif cmd == BrowserCommandType.TYPE:
        text = params.get("text") or params.get("arg_1") or ""
        params["text"] = str(text)
    elif cmd == BrowserCommandType.PRESS:
        key = params.get("key") or params.get("arg_0") or "Enter"
        params["key"] = str(key)

    # Classify risk
    target_name = semantic_locator or target_ref or css_selector or params.get("url", "")
    risk_level, req_approval = AdaptiveActionRouter.classify_risk(cmd, str(target_name), params)

    return BrowserAction(
        task_id=task_id,
        command=cmd,
        tab_id=tab_id,
        target_ref=target_ref,
        semantic_locator=semantic_locator,
        css_selector=css_selector,
        params=params,
        risk_level=risk_level,
        requires_approval=req_approval,
    )


from tools.computer_use.bcie.exec_ast import _extract_kwargs


def _extract_constant(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.List):
        return [_extract_constant(e) for e in node.elts]
    if isinstance(node, ast.Dict):
        return {
            _extract_constant(k): _extract_constant(v)
            for k, v in zip(node.keys, node.values)
            if k is not None
        }
    return None
