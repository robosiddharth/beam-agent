"""Unit and integration tests for Phase 8 of Beam Browser Intelligence Engine (BBIE).

Covers:
- Safe AST Validator: Prohibiting imports, dunders, evals, unbounded loops, defs
- Script to BrowserAction Parsing: Translating page.* and browser.* commands
- Bounded Execution Engine: Step limits (max 15), timeouts, human fencing, and step verification
"""

import pytest

from tools.browser.bbie.action_ir import BrowserCommandType
from tools.browser.bbie.exec_ast import (
    SecurityValidationError,
    parse_and_validate_browser_script,
)
from tools.browser.bbie.exec_engine import (
    BrowserExecResult,
    execute_browser_script,
)


# -----------------------------------------------------------------------------
# 1. AST Security Validation Tests
# -----------------------------------------------------------------------------

def test_ast_validator_rejects_imports():
    with pytest.raises(SecurityValidationError, match="`import` statements are strictly forbidden"):
        parse_and_validate_browser_script("import os\npage.open('https://example.com')")

    with pytest.raises(SecurityValidationError, match="`from ... import` statements are strictly forbidden"):
        parse_and_validate_browser_script("from subprocess import run\npage.open('https://example.com')")


def test_ast_validator_rejects_dunders():
    with pytest.raises(SecurityValidationError, match="Dunder and private attribute access"):
        parse_and_validate_browser_script("x = page.__class__.__subclasses__()")


def test_ast_validator_rejects_forbidden_builtins():
    with pytest.raises(SecurityValidationError, match="builtin 'eval'"):
        parse_and_validate_browser_script("eval('page.click(\"@e1\")')")

    with pytest.raises(SecurityValidationError, match="builtin 'open'"):
        parse_and_validate_browser_script("f = open('/etc/passwd')")


def test_ast_validator_rejects_unbounded_loops_and_functions():
    with pytest.raises(SecurityValidationError, match="Unbounded `while` loops are forbidden"):
        parse_and_validate_browser_script("while True:\n    page.click('@e1')")

    with pytest.raises(SecurityValidationError, match="Function definitions"):
        parse_and_validate_browser_script("def attack():\n    page.click('@e1')")


def test_ast_validator_rejects_excessive_loop_range():
    with pytest.raises(SecurityValidationError, match="Loop range exceeds maximum iterations"):
        parse_and_validate_browser_script("for i in range(100):\n    page.scroll()")


# -----------------------------------------------------------------------------
# 2. Parsing to BrowserAction IR Tests
# -----------------------------------------------------------------------------

def test_parse_valid_browser_script():
    script = """
page.open("https://store.example.com")
page.type("@e1", text="mechanical keyboard")
page.click("@e2")
page.press("Enter")
page.scroll(direction="down", amount=400)
"""
    actions = parse_and_validate_browser_script(script, task_id="test_script_task")
    assert len(actions) == 5

    assert actions[0].command == BrowserCommandType.OPEN
    assert actions[0].params.get("url") == "https://store.example.com"

    assert actions[1].command == BrowserCommandType.TYPE
    assert actions[1].target_ref == "@e1"
    assert actions[1].params.get("text") == "mechanical keyboard"

    assert actions[2].command == BrowserCommandType.CLICK
    assert actions[2].target_ref == "@e2"

    assert actions[3].command == BrowserCommandType.PRESS
    assert actions[3].params.get("key") == "Enter"

    assert actions[4].command == BrowserCommandType.SCROLL
    assert actions[4].params.get("direction") == "down"


def test_parse_chained_semantic_locator():
    script = 'page.find(role="button", name="Add to Cart").click()'
    actions = parse_and_validate_browser_script(script)
    assert len(actions) == 1
    assert actions[0].command == BrowserCommandType.CLICK
    assert actions[0].semantic_locator == "button:Add to Cart"


# -----------------------------------------------------------------------------
# 3. Execution Engine Tests
# -----------------------------------------------------------------------------

def test_execute_browser_script_successful():
    script = """
page.open("https://docs.python.org")
page.type("@e1", text="asyncio")
page.click("@e2")
"""
    dispatched_calls = []

    def mock_dispatch(cmd, args):
        dispatched_calls.append((cmd, args))
        return {"success": True, "returncode": 0}

    result = execute_browser_script(
        script,
        task_id="t_exec",
        dispatch_fn=mock_dispatch,
    )

    assert result.ok is True
    assert result.executed_count == 3
    assert result.total_count == 3
    assert len(dispatched_calls) == 3
    assert dispatched_calls[0] == ("open", ["https://docs.python.org"])
    assert dispatched_calls[1] == ("type", ["@e1", "asyncio"])
    assert dispatched_calls[2] == ("click", ["@e2"])


def test_execute_browser_script_human_lease_fence():
    script = 'page.click("@e1")'

    # Human lease is active -> script must immediately reject!
    result = execute_browser_script(
        script,
        is_human_lease_active=True,
    )
    assert result.ok is False
    assert result.executed_count == 0
    assert "Human lease is currently active" in result.error


def test_execute_browser_script_ssrf_blocking():
    script = 'page.open("http://169.254.169.254/latest/meta-data")'

    result = execute_browser_script(script)
    assert result.ok is False
    assert result.executed_count == 0
    assert "SSRF Protection" in result.error


def test_execute_browser_script_handles_step_failure():
    script = """
page.open("https://example.com")
page.click("@e_bad")
page.click("@e_never_reached")
"""

    def mock_dispatch(cmd, args):
        if "@e_bad" in args:
            return {"success": False, "returncode": 1, "error": "Element not clickable"}
        return {"success": True, "returncode": 0}

    result = execute_browser_script(
        script,
        dispatch_fn=mock_dispatch,
    )

    assert result.ok is False
    assert result.executed_count == 2  # Failed on step 2
    assert result.total_count == 3
    assert "verification failed" in result.error
