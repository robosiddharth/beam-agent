"""
Re-export of Beam Virtual Mouse Driver for tools.computer_use integration.
"""

from agent.virtual_mouse import (
    VirtualCursorState,
    VirtualMouseEvent,
    VirtualMouseDriver,
    get_virtual_mouse,
)

__all__ = [
    "VirtualCursorState",
    "VirtualMouseDriver",
    "VirtualMouseEvent",
    "get_virtual_mouse",
]
