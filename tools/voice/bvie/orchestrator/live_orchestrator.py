"""Live Full-Duplex Agent Orchestrator for BVIE.

Coordinates speculative LLM pre-warming, async tool execution with latency fillers,
and context synchronization.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from tools.voice.bvie.orchestrator.barge_in_controller import BargeInController
from tools.voice.bvie.orchestrator.context_ledger import SpokenWordContextLedger

logger = logging.getLogger(__name__)


class OrchestratorState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    SPECULATIVE_PREWARM = "speculative_prewarm"
    THINKING = "thinking"
    SPEAKING = "speaking"
    TOOL_RUNNING = "tool_running"


@dataclass
class TurnTelemetry:
    turn_id: str
    user_transcript: str
    assistant_response: str
    time_to_first_audio_ms: float
    total_turn_duration_ms: float
    was_barge_in: bool
    used_speculative_prewarm: bool
    filler_injected: bool


class LiveVoiceOrchestrator:
    """Master full-duplex orchestrator connecting STT, LLM, Tools, Context Ledger, and TTS."""

    LATENCY_FILLER_THRESHOLD_MS = 600.0

    _DEFAULT_FILLERS = [
        "Looking into that for you...",
        "Checking that right now...",
        "One moment, pulling that up...",
        "Let me check that...",
    ]

    def __init__(
        self,
        barge_in_controller: Optional[BargeInController] = None,
        context_ledger: Optional[SpokenWordContextLedger] = None,
        stt_engine: Any = None,
    ) -> None:
        self.barge_in = barge_in_controller or BargeInController()
        self.ledger = context_ledger or SpokenWordContextLedger()
        self.stt_engine = stt_engine
        self.state = OrchestratorState.IDLE

        self._active_llm_stream = None
        self._speculative_transcript = ""
        self._speculative_prewarmed = False
        self._filler_index = 0
        self._prewarm_callbacks: List[Callable[[str], None]] = []
        self._lock = threading.Lock()

    def register_prewarm_callback(self, callback: Callable[[str], None]) -> None:
        self._prewarm_callbacks.append(callback)

    def on_stt_partial(self, partial_text: str) -> bool:
        triggered = self.on_partial_transcript(partial_text)
        if triggered:
            for cb in self._prewarm_callbacks:
                try:
                    cb(partial_text)
                except Exception as e:
                    logger.debug("Prewarm callback error: %s", e)
        return triggered

    def on_stt_final(self, final_text: str) -> str:
        return self.on_turn_complete(final_text)

    def on_partial_transcript(self, partial_text: str) -> bool:
        """Evaluates whether to trigger speculative LLM pre-warming."""
        with self._lock:
            self.state = OrchestratorState.LISTENING
            words = partial_text.strip().split()
            # Speculative pre-warming starts when user has spoken at least 5 words with stable intent
            if len(words) >= 5 and partial_text != self._speculative_transcript:
                self._speculative_transcript = partial_text
                self._speculative_prewarmed = True
                self.state = OrchestratorState.SPECULATIVE_PREWARM
                logger.debug("Speculative Pre-Warming triggered for: '%s'", partial_text)
                return True
            return False

    def on_turn_complete(self, final_text: str) -> str:
        """Processes final user transcript and advances state machine to THINKING."""
        with self._lock:
            self.state = OrchestratorState.THINKING
            self._speculative_transcript = ""
            return final_text

    def execute_async_tool_with_filler_check(
        self,
        tool_fn: Callable[[], Any],
        speak_filler_callback: Optional[Callable[[str], None]] = None,
    ) -> Tuple[Any, bool]:
        """Runs tool in background, injecting a natural filler if execution exceeds 600ms."""
        self.state = OrchestratorState.TOOL_RUNNING
        started_at = time.monotonic()
        filler_injected = False

        result_container: List[Any] = []
        error_container: List[Exception] = []
        done_event = threading.Event()

        def _worker():
            try:
                res = tool_fn()
                result_container.append(res)
            except Exception as e:
                error_container.append(e)
            finally:
                done_event.set()

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

        # Wait up to 600ms
        finished = done_event.wait(timeout=self.LATENCY_FILLER_THRESHOLD_MS / 1000.0)

        if not finished:
            # Latency exceeded 600ms: inject conversational filler
            filler_text = self._DEFAULT_FILLERS[self._filler_index % len(self._DEFAULT_FILLERS)]
            self._filler_index += 1
            filler_injected = True
            logger.info("Tool latency > 600ms: Injected conversational filler: '%s'", filler_text)
            if speak_filler_callback:
                speak_filler_callback(filler_text)

            # Wait for completion
            done_event.wait()

        if error_container:
            raise error_container[0]

        return (result_container[0] if result_container else None), filler_injected

    def on_assistant_speaking_started(self, turn_id: str, text: str) -> None:
        with self._lock:
            self.state = OrchestratorState.SPEAKING
            self.ledger.start_assistant_turn(turn_id, text)

    def on_barge_in(self) -> str:
        """Handles user interruption: triggers cancellation and truncates context ledger."""
        with self._lock:
            self.barge_in.trigger_barge_in()
            truncated_history = self.ledger.record_barge_in()
            self.state = OrchestratorState.LISTENING
            return truncated_history

    def reset(self) -> None:
        with self._lock:
            self.state = OrchestratorState.IDLE
            self._speculative_prewarmed = False
            self.barge_in.reset()
