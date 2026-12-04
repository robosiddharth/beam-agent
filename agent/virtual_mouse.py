"""
Beam Decoupled Virtual AI Mouse Engine
Independent virtual cursor and input injection that operates strictly without
hijacking or moving the user's physical hardware mouse cursor.

Key Capabilities:
1. Physical Mouse Protection: Never calls SetCursorPos or interferes with hardware pointer.
2. Ghost Window Drilling: If a target element is behind the Ghost Overlay HUD, automatically
   drills down through the Z-order to resolve the underlying window and posts messages directly
   to its client coordinates.
3. Decoupled Dual Cursor: Maintains its own independent coordinates (virtual_x, virtual_y)
   and emits telemetry so the Ghost HUD can render an ambient Signal Amber visual pointer.
"""

from __future__ import annotations

import logging
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("agent.virtual_mouse")

# Win32 Constants
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_CHAR = 0x0102
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101

MK_LBUTTON = 0x0001
MK_RBUTTON = 0x0002
MK_MBUTTON = 0x0010

GW_HWNDNEXT = 2
GW_CHILD = 5

WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
GWL_EXSTYLE = -20


@dataclass
class VirtualCursorState:
    x: int = 0
    y: int = 0
    button_down: Optional[str] = None
    is_active: bool = False
    last_action: str = "idle"
    target_window_title: Optional[str] = None
    behind_overlay: bool = False


@dataclass
class VirtualMouseEvent:
    action: str  # "move", "click", "double_click", "drag", "scroll", "type"
    x: int
    y: int
    button: str = "left"
    delta: int = 0
    timestamp: float = field(default_factory=time.time)
    behind_overlay: bool = False
    details: dict[str, Any] = field(default_factory=dict)


class VirtualMouseDriver:
    """
    Direct background message-based input injection engine.
    Controls target applications directly without modifying the Windows hardware cursor.
    """

    def __init__(self, overlay_window_titles: Optional[list[str]] = None):
        self.state = VirtualCursorState()
        self.overlay_window_titles = [
            t.lower() for t in (overlay_window_titles or ["beam hud", "beam overlay", "ghost hud", "beam"])
        ]
        self._listeners: list[Callable[[VirtualMouseEvent], None]] = []
        self._user32 = None

        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                self._user32 = ctypes.windll.user32
                # Configure x64 Win32 signatures
                self._user32.WindowFromPoint.argtypes = [wintypes.POINT]
                self._user32.WindowFromPoint.restype = wintypes.HWND
                self._user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
                self._user32.GetWindow.restype = wintypes.HWND
                self._user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
                self._user32.ScreenToClient.restype = wintypes.BOOL
                self._user32.PostMessageW.argtypes = [
                    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
                ]
                self._user32.PostMessageW.restype = wintypes.BOOL
                if hasattr(self._user32, "IsWindowVisible"):
                    self._user32.IsWindowVisible.argtypes = [wintypes.HWND]
                    self._user32.IsWindowVisible.restype = wintypes.BOOL
            except Exception as e:
                logger.debug("Win32 ctypes initialization deferred or unavailable: %s", e)

    def add_event_listener(self, listener: Callable[[VirtualMouseEvent], None]) -> None:
        """Register a callback for virtual cursor telemetry and UI overlay feedback."""
        self._listeners.append(listener)

    def remove_event_listener(self, listener: Callable[[VirtualMouseEvent], None]) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    def _broadcast(self, event: VirtualMouseEvent) -> None:
        for cb in self._listeners:
            try:
                cb(event)
            except Exception as e:
                logger.debug("Virtual mouse listener error: %s", e)

    def _get_window_text(self, hwnd: int) -> str:
        if not self._user32 or not hwnd:
            return ""
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(512)
            self._user32.GetWindowTextW(hwnd, buf, 512)
            return buf.value
        except Exception:
            return ""

    def _is_overlay_window(self, hwnd: int) -> bool:
        """Determine if an HWND belongs to the Ghost Overlay / Beam HUD."""
        if not hwnd:
            return False
        title = self._get_window_text(hwnd).lower()
        if any(needle in title for needle in self.overlay_window_titles):
            return True
        return False

    def resolve_target_window(self, x: int, y: int) -> tuple[Optional[int], bool]:
        """
        Locates the target application window under (x, y).
        If (x, y) is covered by the Ghost Overlay HUD, drills down through the Z-order
        to return the TRUE underlying application window.
        Returns: (hwnd, was_behind_overlay)
        """
        if not self._user32:
            return None, False

        try:
            from ctypes import wintypes
            pt = wintypes.POINT(x, y)
            hwnd = self._user32.WindowFromPoint(pt)
            if not hwnd:
                return None, False

            behind_overlay = False
            # Check if top window is the Ghost Overlay
            if self._is_overlay_window(hwnd):
                behind_overlay = True
                # Drill down the Z-order to find the application beneath
                next_hwnd = hwnd
                found_hwnd = None
                while next_hwnd:
                    next_hwnd = self._user32.GetWindow(next_hwnd, GW_HWNDNEXT)
                    if next_hwnd and not self._is_overlay_window(next_hwnd):
                        if hasattr(self._user32, "IsWindowVisible") and not self._user32.IsWindowVisible(next_hwnd):
                            continue
                        found_hwnd = next_hwnd
                        break
                if found_hwnd:
                    hwnd = found_hwnd

            return hwnd, behind_overlay
        except Exception as e:
            logger.debug("Failed resolving window at (%d, %d): %s", x, y, e)
            return None, False

    def _to_client_coords(self, hwnd: int, screen_x: int, screen_y: int) -> tuple[int, int]:
        """Converts screen coordinates to client coordinates for the target window."""
        if not self._user32 or not hwnd:
            return screen_x, screen_y

        try:
            import ctypes
            from ctypes import wintypes
            pt = wintypes.POINT(screen_x, screen_y)
            if self._user32.ScreenToClient(hwnd, ctypes.byref(pt)):
                return pt.x, pt.y
        except Exception:
            pass
        return screen_x, screen_y

    def _make_lparam(self, client_x: int, client_y: int) -> int:
        """Packs client (x, y) into a Win32 LPARAM (handles signed / negative coords safely)."""
        return ((client_y & 0xFFFF) << 16) | (client_x & 0xFFFF)

    def move_to(self, x: int, y: int) -> VirtualMouseEvent:
        """
        Updates the virtual mouse coordinates and sends background WM_MOUSEMOVE
        to the target window without moving the hardware cursor.
        """
        hwnd, behind_overlay = self.resolve_target_window(x, y)
        self.state.x = x
        self.state.y = y
        self.state.is_active = True
        self.state.last_action = "move"
        self.state.behind_overlay = behind_overlay

        if hwnd and self._user32:
            try:
                cx, cy = self._to_client_coords(hwnd, x, y)
                lparam = self._make_lparam(cx, cy)
                self._user32.PostMessageW(hwnd, WM_MOUSEMOVE, 0, lparam)
            except Exception as e:
                logger.debug("Virtual mouse move_to PostMessageW failed: %s", e)

        event = VirtualMouseEvent(
            action="move",
            x=x,
            y=y,
            behind_overlay=behind_overlay,
            details={"hwnd": hex(hwnd) if hwnd else None}
        )
        self._broadcast(event)
        return event

    def click(
        self,
        x: Optional[int] = None,
        y: Optional[int] = None,
        button: str = "left",
        click_count: int = 1,
    ) -> VirtualMouseEvent:
        """
        Dispatches a virtual click directly into the target window's message queue.
        If the target is behind the Ghost Overlay, the click passes underneath the overlay
        without activating or intercepting the overlay.
        """
        target_x = x if x is not None else self.state.x
        target_y = y if y is not None else self.state.y

        hwnd, behind_overlay = self.resolve_target_window(target_x, target_y)
        self.state.x = target_x
        self.state.y = target_y
        self.state.is_active = True
        self.state.last_action = f"click_{button}"
        self.state.behind_overlay = behind_overlay

        btn_lower = button.lower()
        if btn_lower == "right":
            down_msg, up_msg, wparam = WM_RBUTTONDOWN, WM_RBUTTONUP, MK_RBUTTON
        elif btn_lower == "middle":
            down_msg, up_msg, wparam = WM_MBUTTONDOWN, WM_MBUTTONUP, MK_MBUTTON
        else:
            down_msg, up_msg, wparam = WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON

        if hwnd and self._user32:
            try:
                cx, cy = self._to_client_coords(hwnd, target_x, target_y)
                lparam = self._make_lparam(cx, cy)

                for _ in range(click_count):
                    self._user32.PostMessageW(hwnd, WM_MOUSEMOVE, 0, lparam)
                    self._user32.PostMessageW(hwnd, down_msg, wparam, lparam)
                    time.sleep(0.04)  # Natural press hold duration
                    self._user32.PostMessageW(hwnd, up_msg, 0, lparam)
                    if click_count > 1:
                        time.sleep(0.05)
            except Exception as e:
                logger.debug("Virtual mouse click PostMessageW failed: %s", e)

        event = VirtualMouseEvent(
            action="double_click" if click_count == 2 else "click",
            x=target_x,
            y=target_y,
            button=button,
            behind_overlay=behind_overlay,
            details={"click_count": click_count, "hwnd": hex(hwnd) if hwnd else None}
        )
        self._broadcast(event)
        return event

    def scroll(
        self,
        x: Optional[int] = None,
        y: Optional[int] = None,
        direction: str = "down",
        amount: int = 3,
    ) -> VirtualMouseEvent:
        """Scrolls the target window underneath without modifying physical mouse wheel."""
        target_x = x if x is not None else self.state.x
        target_y = y if y is not None else self.state.y

        hwnd, behind_overlay = self.resolve_target_window(target_x, target_y)
        wheel_delta = 120 * amount * (-1 if direction.lower() == "down" else 1)

        if hwnd and self._user32:
            try:
                cx, cy = self._to_client_coords(hwnd, target_x, target_y)
                lparam = self._make_lparam(cx, cy)
                wparam = (wheel_delta & 0xFFFF) << 16
                self._user32.PostMessageW(hwnd, WM_MOUSEWHEEL, wparam, lparam)
            except Exception as e:
                logger.debug("Virtual mouse scroll PostMessageW failed: %s", e)

        event = VirtualMouseEvent(
            action="scroll",
            x=target_x,
            y=target_y,
            delta=wheel_delta,
            behind_overlay=behind_overlay,
            details={"direction": direction, "amount": amount, "hwnd": hex(hwnd) if hwnd else None}
        )
        self._broadcast(event)
        return event

    def type_text(self, text: str, hwnd: Optional[int] = None) -> None:
        """Types characters directly into the window message queue."""
        if not self._user32:
            return

        try:
            target_hwnd = hwnd or self.resolve_target_window(self.state.x, self.state.y)[0]
            if not target_hwnd:
                return

            for ch in text:
                self._user32.PostMessageW(target_hwnd, WM_CHAR, ord(ch), 0)
                time.sleep(0.01)
        except Exception as e:
            logger.debug("Virtual mouse type_text PostMessageW failed: %s", e)


# Global singleton instance for the process
_global_virtual_mouse: Optional[VirtualMouseDriver] = None


def get_virtual_mouse() -> VirtualMouseDriver:
    global _global_virtual_mouse
    if _global_virtual_mouse is None:
        _global_virtual_mouse = VirtualMouseDriver()
    return _global_virtual_mouse
