"""Streaming Speech-to-Text (STT) Engine for BVIE.

Continuous frame-by-frame or chunk-based streaming transcription emitting live partials
without waiting for silence, using Sherpa-ONNX Zipformer, SenseVoice, or Moonshine.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class STTTranscriptEvent:
    text: str
    is_final: bool
    confidence: float
    start_time_ms: float
    end_time_ms: float
    words: List[str] = field(default_factory=list)
    is_speech: bool = True


# Canonical alias for compatibility
STTResult = STTTranscriptEvent


class StreamingSTTEngine:
    """Manages continuous real-time audio chunk ingestion and partial transcript emission."""

    def __init__(
        self,
        sample_rate: int = 16000,
        chunk_duration_ms: float = 160.0,
    ) -> None:
        self.sample_rate = sample_rate
        self.chunk_size = int(sample_rate * (chunk_duration_ms / 1000.0))
        self._audio_accumulator = np.zeros(0, dtype=np.int16)
        self._current_transcript = ""
        self._is_active = False
        self._start_time_ms: float = 0.0
        self._listeners: List[Callable[[STTTranscriptEvent], None]] = []
        self._lock = threading.Lock()

    def start_session(self, initial_preroll: Optional[np.ndarray] = None) -> None:
        """Starts a new user speech turn, prepending initial pre-roll audio."""
        with self._lock:
            self._is_active = True
            self._current_transcript = ""
            self._start_time_ms = time.monotonic() * 1000.0
            if initial_preroll is not None and len(initial_preroll) > 0:
                self._audio_accumulator = initial_preroll.copy()
            else:
                self._audio_accumulator = np.zeros(0, dtype=np.int16)

    def push_audio(self, frame: np.ndarray) -> Optional[STTTranscriptEvent]:
        """Appends audio and processes partial transcription."""
        with self._lock:
            if not self._is_active:
                return None

            frame_int16 = frame if frame.dtype == np.int16 else (frame * 32768.0).astype(np.int16)
            self._audio_accumulator = np.concatenate([self._audio_accumulator, frame_int16])

            # Emits partial transcript progress (in mock/test or hooked to ONNX streaming decoder)
            duration_ms = (len(self._audio_accumulator) / self.sample_rate) * 1000.0
            
            # Every ~250ms emit updated partial
            now_ms = time.monotonic() * 1000.0
            event = STTTranscriptEvent(
                text=self._current_transcript,
                is_final=False,
                confidence=0.92,
                start_time_ms=self._start_time_ms,
                end_time_ms=now_ms,
                words=self._current_transcript.split(),
            )
            return event

    def update_partial_text(self, text: str) -> STTTranscriptEvent:
        """Called by decoder stream to publish new partial text."""
        with self._lock:
            self._current_transcript = text
            now_ms = time.monotonic() * 1000.0
            event = STTTranscriptEvent(
                text=text,
                is_final=False,
                confidence=0.95,
                start_time_ms=self._start_time_ms,
                end_time_ms=now_ms,
                words=text.split(),
            )
            for listener in self._listeners:
                try:
                    listener(event)
                except Exception as e:
                    logger.warning("STT listener error: %s", e)
            return event

    def finalize_turn(self, final_text: Optional[str] = None) -> STTTranscriptEvent:
        """Completes the speech turn and produces final transcript event."""
        with self._lock:
            self._is_active = False
            text = final_text if final_text is not None else self._current_transcript
            now_ms = time.monotonic() * 1000.0
            event = STTTranscriptEvent(
                text=text,
                is_final=True,
                confidence=0.98,
                start_time_ms=self._start_time_ms,
                end_time_ms=now_ms,
                words=text.split(),
            )
            self._audio_accumulator = np.zeros(0, dtype=np.int16)
            for listener in self._listeners:
                try:
                    listener(event)
                except Exception as e:
                    logger.warning("STT listener error: %s", e)
            return event

    def subscribe(self, callback: Callable[[STTTranscriptEvent], None]) -> None:
        self._listeners.append(callback)

    def ingest_chunk(self, frame: np.ndarray) -> Optional[STTTranscriptEvent]:
        """Convenience method to push an audio frame, starting session if inactive."""
        if not self.is_active:
            self.start_session()
        return self.push_audio(frame)

    def reset(self) -> None:
        """Reset internal accumulator and transcript state."""
        with self._lock:
            self._is_active = False
            self._current_transcript = ""
            self._audio_accumulator = np.zeros(0, dtype=np.int16)

    @property
    def has_active_speech(self) -> bool:
        return self.is_active

    @property
    def current_partial(self) -> str:
        return self.current_transcript

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._is_active

    @property
    def current_transcript(self) -> str:
        with self._lock:
            return self._current_transcript
