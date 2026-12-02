import json
import pytest
from unittest.mock import MagicMock, patch

from tools.computer_use import tool
from tools.computer_use import settings as cu_settings


def test_computer_use_settings_defaults():
    defaults = cu_settings.DEFAULTS
    assert defaults["default_delivery_mode"] == "foreground"
    assert defaults["hud_auto_open"] is True
    assert defaults["verify_after_actions"] is True
    assert defaults["audit_journal"] is True
    assert defaults["max_actions_per_minute"] == 120
    assert defaults["bcie_shadow_mode"] is True
    assert defaults["bcie_exec_enabled"] is True

    assert cu_settings.default_delivery_mode() == "foreground"
    assert cu_settings.hud_auto_open() is True
    assert cu_settings.verify_after_actions() is True
    assert cu_settings.audit_journal_enabled() is True
    assert cu_settings.max_actions_per_minute() == 120
    assert cu_settings.bcie_shadow_mode() is True
    assert cu_settings.bcie_exec_enabled() is True


def test_computer_use_status_payload():
    from tools.computer_use.permissions import computer_use_status
    status = computer_use_status()
    assert "settings" in status
    assert status["settings"]["default_delivery_mode"] == "foreground"
    assert status["settings"]["hud_auto_open"] is True
    assert status["install_scope"] == "machine"


def test_action_budget_limit_and_reset():
    session_id = "test_session_budget"
    tool._reset_action_budget(session_id)

    with patch("tools.computer_use.settings.max_actions_per_minute", return_value=3):
        # 3 calls should succeed within a minute
        assert tool._action_budget_exceeded(session_id) is False
        assert tool._action_budget_exceeded(session_id) is False
        assert tool._action_budget_exceeded(session_id) is False
        # 4th call exceeds
        assert tool._action_budget_exceeded(session_id) is True

    # Reset clears the session deque
    tool._reset_action_budget(session_id)
    with patch("tools.computer_use.settings.max_actions_per_minute", return_value=3):
        assert tool._action_budget_exceeded(session_id) is False


def test_handle_computer_use_delivery_mode_fill():
    # If delivery_mode is omitted on input action, it is filled from default_delivery_mode()
    recorded_calls = []

    def fake_dispatch(backend, action, args, fence=None, session_id=None):
        recorded_calls.append(dict(args))
        return '{"ok": true}'

    with patch("tools.computer_use.tool._default_delivery", return_value="foreground"), \
         patch("tools.computer_use.tool._reject_unsafe", return_value=None), \
         patch("tools.computer_use.tool._action_budget_exceeded", return_value=False), \
         patch("tools.computer_use.tool._new_backend", return_value=MagicMock()), \
         patch("tools.computer_use.tool._request_approval", return_value=None), \
         patch("tools.computer_use.tool._dispatch", side_effect=fake_dispatch), \
         patch("tools.computer_use.audit.record"):

        res = tool.handle_computer_use({"action": "click", "coordinate": [100, 100]})
        parsed = json.loads(res)
        assert parsed["ok"] is True
        assert len(recorded_calls) == 1
        assert recorded_calls[0]["delivery_mode"] == "foreground"
