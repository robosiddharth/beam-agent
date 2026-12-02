import sys
import unittest
from unittest.mock import MagicMock, patch

from agent.virtual_mouse import (
    VirtualCursorState,
    VirtualMouseEvent,
    VirtualMouseDriver,
    get_virtual_mouse,
)


class TestVirtualMouseDriver(unittest.TestCase):
    def setUp(self):
        self.driver = VirtualMouseDriver(overlay_window_titles=["beam hud", "ghost hud"])

    def test_initial_state(self):
        state = self.driver.state
        self.assertEqual(state.x, 0)
        self.assertEqual(state.y, 0)
        self.assertEqual(state.is_active, False)
        self.assertEqual(state.last_action, "idle")

    def test_move_updates_state_and_broadcasts(self):
        events = []
        self.driver.add_event_listener(events.append)

        evt = self.driver.move_to(350, 420)

        self.assertEqual(self.driver.state.x, 350)
        self.assertEqual(self.driver.state.y, 420)
        self.assertEqual(self.driver.state.is_active, True)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].action, "move")
        self.assertEqual(events[0].x, 350)
        self.assertEqual(events[0].y, 420)

    def test_click_dispatches_and_broadcasts(self):
        events = []
        self.driver.add_event_listener(events.append)

        evt = self.driver.click(100, 200, button="left")

        self.assertEqual(self.driver.state.x, 100)
        self.assertEqual(self.driver.state.y, 200)
        self.assertEqual(evt.action, "click")
        self.assertEqual(evt.button, "left")
        self.assertEqual(len(events), 1)

    def test_double_click_dispatches(self):
        events = []
        self.driver.add_event_listener(events.append)

        evt = self.driver.click(150, 250, button="left", click_count=2)

        self.assertEqual(evt.action, "double_click")
        self.assertEqual(evt.details.get("click_count"), 2)

    def test_scroll_dispatches_with_delta(self):
        events = []
        self.driver.add_event_listener(events.append)

        evt = self.driver.scroll(50, 50, direction="down", amount=5)

        self.assertEqual(evt.action, "scroll")
        self.assertEqual(evt.delta, -600)  # 120 * 5 * -1

        evt_up = self.driver.scroll(50, 50, direction="up", amount=3)
        self.assertEqual(evt_up.delta, 360)

    def test_ghost_overlay_drilling_mock(self):
        """Verify that when a point hits the Ghost Overlay HUD, it drills down to the underlying window."""
        mock_user32 = MagicMock()
        # WindowFromPoint returns overlay HWND 0x1000
        mock_user32.WindowFromPoint.return_value = 0x1000
        # GetWindowTextW on 0x1000 says "Beam HUD"
        # GetWindowTextW on 0x2000 says "Visual Studio Code"
        def mock_get_window_text(hwnd, buf, max_count):
            if hwnd == 0x1000:
                buf.value = "Beam HUD Overlay"
            else:
                buf.value = "Visual Studio Code"
            return len(buf.value)

        mock_user32.GetWindowTextW.side_effect = mock_get_window_text
        # GetWindow(0x1000, GW_HWNDNEXT) returns 0x2000 (target app)
        mock_user32.GetWindow.return_value = 0x2000

        self.driver._user32 = mock_user32

        hwnd, behind_overlay = self.driver.resolve_target_window(500, 300)

        self.assertTrue(behind_overlay, "Should detect that coordinates were behind overlay")
        self.assertEqual(hwnd, 0x2000, "Should drill down to the underlying target application window")

    def test_no_hardware_cursor_hijacking(self):
        """Confirm that SetCursorPos is NEVER called or referenced in VirtualMouseDriver."""
        mock_user32 = MagicMock()
        self.driver._user32 = mock_user32

        self.driver.move_to(800, 600)
        self.driver.click(800, 600)
        self.driver.scroll(800, 600)

        # Ensure SetCursorPos was never called
        self.assertFalse(mock_user32.SetCursorPos.called, "SetCursorPos must NEVER be called")


if __name__ == "__main__":
    unittest.main()
