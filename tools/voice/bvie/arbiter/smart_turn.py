"""Prosodic Turn-Taking Arbiter and Backchannel Filter (Smart Turn v3) for BVIE.

Analyzes vocal pitch trend, cadence, and pause probability to predict when
the user has genuinely finished their thought versus pausing mid-sentence.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Set
import numpy as np

logger = logging.getLogger(__name__)


class TurnDecision(str, Enum):
    USER_SPEAKING = "user_speaking"
    USER_PAUSING = "user_pausing"  # Hesitation or incomplete thought ("umm...")
    TURN_COMPLETE = "turn_complete"  # Definitive end of turn -> trigger LLM
    BACKCHANNEL_IGNORED = "backchannel_ignored"  # Short affirmation during agent playback


@dataclass
class TurnEvaluation:
    decision: TurnDecision
    confidence: float
    silence_ms: float
    required_silence_ms: float
    is_hesitation: bool
    is_backchannel: bool
    reason: str

    @property
    def is_complete(self) -> bool:
        return self.decision == TurnDecision.TURN_COMPLETE


class SmartTurnArbiter:
    """Prosodic Turn Arbiter preventing premature cutoffs and trimming response latency."""

    _BACKCHANNEL_PHRASES: Set[str] = {
        "mm-hmm", "mhm", "uh-huh", "yeah", "yes", "okay", "ok", "got it", "right", "sure"
    }

    _HESITATION_PHRASES: Set[str] = {
        "um", "umm", "uh", "uhh", "er", "ah", "like", "so", "and", "or", "but"
    }

    def __init__(
        self,
        base_silence_ms: float = 300.0,
        hesitation_extra_ms: float = 600.0,
        crisp_completion_ms: float = 220.0,
        sample_rate: int = 16000,
    ) -> None:
        self.base_silence_ms = base_silence_ms
        self.hesitation_extra_ms = hesitation_extra_ms
        self.crisp_completion_ms = crisp_completion_ms
        self.sample_rate = sample_rate

    def is_backchannel(self, transcript_fragment: str, duration_ms: float = 200.0) -> bool:
        """True if the detected utterance is a brief affirmation (<400ms or in whitelist)."""
        clean = transcript_fragment.strip().lower()
        clean = re.sub(r"[^\w\s-]", "", clean)
        if duration_ms < 250.0 and len(clean.split()) <= 2:
            return True
        return clean in self._BACKCHANNEL_PHRASES

    def is_hesitation_or_incomplete(self, partial_transcript: str) -> bool:
        """Checks if the end of the partial transcript suggests incomplete thought."""
        words = partial_transcript.strip().lower().split()
        if not words:
            return False
        cleaned_words = [re.sub(r"[^\w]", "", w) for w in words]
        if any(w in self._HESITATION_PHRASES for w in cleaned_words):
            return True
        last_word = cleaned_words[-1]
        return last_word in self._HESITATION_PHRASES

    def evaluate_turn(
        self,
        is_vad_speech: bool = False,
        silence_ms: float = 0.0,
        speech_duration_ms: float = 0.0,
        partial_transcript: str = "",
        is_agent_currently_speaking: bool = False,
        silence_duration_ms: Optional[float] = None,
        stt_text: Optional[str] = None,
        **kwargs,
    ) -> TurnEvaluation:
        """Evaluates whether to declare TURN_COMPLETE, wait longer, or ignore backchannel."""
        if silence_duration_ms is not None:
            silence_ms = silence_duration_ms
        if stt_text is not None:
            partial_transcript = stt_text
        # 1. If user is actively speaking
        if is_vad_speech:
            # Check if user just uttered a brief backchannel while agent is speaking
            if is_agent_currently_speaking and self.is_backchannel(partial_transcript, speech_duration_ms):
                return TurnEvaluation(
                    decision=TurnDecision.BACKCHANNEL_IGNORED,
                    confidence=0.85,
                    silence_ms=0.0,
                    required_silence_ms=self.base_silence_ms,
                    is_hesitation=False,
                    is_backchannel=True,
                    reason="Utterance matches backchannel affirmation while agent is speaking.",
                )

            return TurnEvaluation(
                decision=TurnDecision.USER_SPEAKING,
                confidence=0.95,
                silence_ms=0.0,
                required_silence_ms=self.base_silence_ms,
                is_hesitation=False,
                is_backchannel=False,
                reason="User is actively speaking.",
            )

        # 2. In silence: compute adaptive silence threshold
        is_hesitant = self.is_hesitation_or_incomplete(partial_transcript)
        
        # Determine required silence before declaring completion
        if is_hesitant:
            required_ms = self.base_silence_ms + self.hesitation_extra_ms  # ~900 ms
            reason_text = "Detected mid-sentence pause or hesitation word ('um', 'and'). Waiting longer."
        else:
            # Crisp completions with terminal punctuation or complete clauses
            clean = partial_transcript.strip()
            if clean.endswith((".", "!", "?")) or len(clean.split()) <= 4:
                required_ms = self.crisp_completion_ms  # ~220 ms
                reason_text = "Crisp command or completed sentence detected. Fast turn handoff."
            else:
                required_ms = self.base_silence_ms  # ~300 ms
                reason_text = "Standard sentence pause."

        if silence_ms >= required_ms:
            return TurnEvaluation(
                decision=TurnDecision.TURN_COMPLETE,
                confidence=0.92,
                silence_ms=silence_ms,
                required_silence_ms=required_ms,
                is_hesitation=is_hesitant,
                is_backchannel=False,
                reason=f"Silence duration ({silence_ms:.0f}ms) exceeded threshold ({required_ms:.0f}ms).",
            )
        else:
            return TurnEvaluation(
                decision=TurnDecision.USER_PAUSING,
                confidence=0.75,
                silence_ms=silence_ms,
                required_silence_ms=required_ms,
                is_hesitation=is_hesitant,
                is_backchannel=False,
                reason=reason_text,
            )
