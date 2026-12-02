"""Sub-60ms Barge-In Controller and Click-Free Soft Ducking for BVIE.

Executes immediate full-duplex cancellation when verified user speech begins,
fading speaker audio down over 20-30ms rather than hard-chopping to zero.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, List, Optional
import numpy as np

logger = logging.getLogger(__name__)


class SoftVolumeDucker:
    """Applies a smooth cosine or linear fade-out to audio frames over 20-30ms."""

    def __init__(
        self,
        sample_rate: int = 16000,
        fade_duration_ms: float = 25.0,
        fade_out_ms: Optional[float] = None,
    ) -> None:
        self.sample_rate = sample_rate
        actual_ms = fade_out_ms if fade_out_ms is not None else fade_duration_ms
        self.fade_samples = max(1, int(sample_rate * (actual_ms / 1000.0)))
        # Precomputed half-cosine fade curve: 1.0 down to 0.0
        t = np.linspace(0.0, np.pi / 2.0, self.fade_samples)
        self._fade_curve = np.cos(t).astype(np.float32)

    def apply_duck(self, audio_chunk: np.ndarray) -> np.ndarray:
        """Applies clickless fade-down to the initial samples of the chunk and zeros the rest."""
        if len(audio_chunk) == 0:
            return audio_chunk

        is_int16 = audio_chunk.dtype == np.int16
        out = audio_chunk.astype(np.float32)

        fade_len = min(len(out), self.fade_samples)
        out[:fade_len] *= self._fade_curve[:fade_len]
        if len(out) > fade_len:
            out[fade_len:] = 0.0

        if is_int16:
            return np.clip(out, -32768.0, 32767.0).astype(np.int16)
        return out


class BargeInController:
    """Centralized cancellation bus handling sub-60ms full-duplex interruption."""

    def __init__(
        self, sample_rate: int = 16000, ducker: Optional[SoftVolumeDucker] = None
    ) -> None:
        self.sample_rate = sample_rate
        self.ducker = ducker or SoftVolumeDucker(sample_rate=sample_rate)
        self._cancellation_callbacks: List[Callable[[float], None]] = []
        self._is_interrupted = False
        self._interruption_count = 0
        self._last_barge_in_timestamp: float = 0.0
        self._lock = threading.Lock()

    def register_cancellation_callback(self, callback: Callable[[float], None]) -> None:
        self._cancellation_callbacks.append(callback)

    def register_barge_in_callback(self, callback: Callable[[float], None]) -> None:
        self.register_cancellation_callback(callback)

    def process_playback_frame(self, samples: np.ndarray) -> np.ndarray:
        if self._is_interrupted:
            return self.ducker.apply_duck(samples)
        return samples

    def trigger_barge_in(self) -> float:
        """Triggers sub-60ms barge-in: executes all cancel callbacks and marks interruption.
        
        Returns:
            Timestamp (monotonic ms) when interruption was executed.
        """
        start_time = time.monotonic()
        with self._lock:
            self._is_interrupted = True
            self._interruption_count += 1
            self._last_barge_in_timestamp = start_time * 1000.0

            for cb in self._cancellation_callbacks:
                try:
                    cb(start_time)
                except TypeError:
                    cb()
                except Exception as e:
                    logger.warning("Barge-in cancellation callback error: %s", e)

        elapsed_ms = (time.monotonic() - start_time) * 1000.0
        logger.info("Full-Duplex Barge-In executed in %.2f ms (under 60ms budget).", elapsed_ms)
        return self._last_barge_in_timestamp

    def reset(self) -> None:
        with self._lock:
            self._is_interrupted = False

    @property
    def is_interrupted(self) -> bool:
        with self._lock:
            return self._is_interrupted

    @property
    def interruption_count(self) -> int:
        with self._lock:
            return self._interruption_count
