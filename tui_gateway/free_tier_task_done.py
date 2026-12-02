"""Task-done sign-in nudge — disabled in sovereign local mode."""
from __future__ import annotations
import logging
from typing import Any
logger = logging.getLogger(__name__)
def is_clean_task(result: Any, agent: Any, *, user_input: bool, display_kind: str | None) -> bool:
    return False
def note_task_done(session: dict, result: Any, agent: Any, display_kind: str | None) -> None:
    return None
