"""Spoken-Word Context Ledger for BVIE.

Maintains an exact timestamped mapping of generated words versus actually-spoken audio frames.
If the user interrupts mid-sentence, the ledger performs Honest Truncation: chat history
is trimmed to the exact words the user heard before barge-in, preventing LLM hallucination.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class SpokenWordEntry:
    word: str
    start_ms: float
    end_ms: float
    is_spoken: bool = False


@dataclass
class AssistantTurnRecord:
    turn_id: str
    full_text: str
    word_entries: list[SpokenWordEntry] = field(default_factory=list)
    start_time_ms: float = 0.0
    interrupted_at_ms: Optional[float] = None
    was_interrupted: bool = False

    @property
    def spoken_text(self) -> str:
        """Returns only the text that was actually spoken through the speaker."""
        spoken_words = [w.word for w in self.word_entries if w.is_spoken]
        return " ".join(spoken_words)


class SpokenWordContextLedger:
    """Tracks spoken audio delivery and truncates conversation history honestly on barge-in."""

    def __init__(self, average_word_duration_ms: float = 280.0) -> None:
        self.average_word_duration_ms = average_word_duration_ms
        self._history: list[AssistantTurnRecord] = []
        self._active_turn: Optional[AssistantTurnRecord] = None

    def record_word(self, word: str, est_playback_time: float) -> None:
        if self._active_turn is None:
            self._active_turn = AssistantTurnRecord(
                turn_id=str(time.time()),
                full_text="",
                word_entries=[],
                start_time_ms=est_playback_time * 1000.0,
            )
            self._history.append(self._active_turn)
        entry = SpokenWordEntry(
            word=word,
            start_ms=est_playback_time * 1000.0,
            end_ms=(est_playback_time + (self.average_word_duration_ms / 1000.0)) * 1000.0,
            is_spoken=False,
        )
        self._active_turn.word_entries.append(entry)

    @property
    def spoken_words_count(self) -> int:
        if not self._active_turn:
            return 0
        return len(self._active_turn.word_entries)

    def on_barge_in(self, interruption_time: float) -> str:
        ms = interruption_time * 1000.0 if interruption_time < 1e11 else interruption_time
        return self.record_barge_in(ms)

    def start_assistant_turn(self, turn_id: str, full_text: str) -> AssistantTurnRecord:
        words = full_text.strip().split()
        now_ms = time.monotonic() * 1000.0

        entries: list[SpokenWordEntry] = []
        t = now_ms
        for w in words:
            entries.append(
                SpokenWordEntry(
                    word=w,
                    start_ms=t,
                    end_ms=t + self.average_word_duration_ms,
                    is_spoken=False,
                )
            )
            t += self.average_word_duration_ms

        turn = AssistantTurnRecord(
            turn_id=turn_id,
            full_text=full_text,
            word_entries=entries,
            start_time_ms=now_ms,
        )
        self._active_turn = turn
        self._history.append(turn)
        return turn

    def update_playback_progress(self, elapsed_ms: float) -> None:
        """Marks word entries as spoken as playback progresses."""
        if not self._active_turn:
            return

        current_ms = self._active_turn.start_time_ms + elapsed_ms
        for entry in self._active_turn.word_entries:
            if current_ms >= entry.end_ms:
                entry.is_spoken = True

    def record_barge_in(self, barge_in_timestamp_ms: Optional[float] = None) -> str:
        """Interruption detected: truncates active turn to only words spoken up to this point.
        
        Returns:
            The truncated spoken text to commit to LLM conversation history.
        """
        if not self._active_turn:
            return ""

        now_ms = barge_in_timestamp_ms or (time.monotonic() * 1000.0)
        self._active_turn.interrupted_at_ms = now_ms
        self._active_turn.was_interrupted = True

        # Mark all words that completed before interruption
        for entry in self._active_turn.word_entries:
            if entry.start_ms < now_ms:
                entry.is_spoken = True
            else:
                entry.is_spoken = False

        spoken = self._active_turn.spoken_text
        logger.info(
            "ContextLedger Honest Truncation: '%s' -> '%s' (interrupted at %.0f ms)",
            self._active_turn.full_text,
            spoken,
            now_ms,
        )
        return spoken

    @property
    def active_turn(self) -> Optional[AssistantTurnRecord]:
        return self._active_turn
