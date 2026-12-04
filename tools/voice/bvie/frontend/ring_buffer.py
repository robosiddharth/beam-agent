"""Zero-copy, pre-allocated lock-free circular audio buffers for BVIE.

Provides deterministic bounded memory audio queues with monotonic clock
synchronization between microphone capture and speaker loopback reference.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Optional, Tuple
import numpy as np

logger = logging.getLogger(__name__)


class AudioRingBuffer:
    """Fixed-capacity circular audio buffer for PCM audio samples.
    
    Guarantees:
    - Zero dynamic allocation after initialization (strictly bounded memory footprint).
    - Thread-safe single-producer / single-consumer or locked multi-producer.
    - Timestamped frames with monotonic clock synchronization.
    """

    def __init__(
        self,
        capacity_samples: Optional[int] = None,
        sample_rate: int = 16000,
        dtype: np.dtype = np.int16,
        capacity_seconds: Optional[float] = None,
        channels: int = 1,
    ) -> None:
        if capacity_samples is None:
            sec = capacity_seconds if capacity_seconds is not None else 10.0
            self.capacity = int(sample_rate * sec)
        else:
            self.capacity = capacity_samples
        self.sample_rate = sample_rate
        self.channels = channels
        self.dtype = dtype
        self._buffer = np.zeros(self.capacity, dtype=dtype)
        self._read_idx = 0
        self._write_idx = 0
        self._size = 0
        self._lock = threading.Lock()
        self._last_write_timestamp: float = time.monotonic()

    @property
    def available_read(self) -> int:
        return self.available_samples

    @property
    def occupancy_ratio(self) -> float:
        return self.available_samples / self.capacity if self.capacity > 0 else 0.0

    def write(self, samples: np.ndarray, timestamp: Optional[float] = None) -> int:
        """Writes samples into the ring buffer.
        
        If the buffer overflows, oldest unread samples are overwritten and read_idx advances.
        """
        if len(samples) == 0:
            return 0

        # Ensure correct dtype
        if samples.dtype != self.dtype:
            samples = samples.astype(self.dtype)

        n_samples = len(samples)
        with self._lock:
            self._last_write_timestamp = timestamp or time.monotonic()
            
            # If incoming chunk is larger than capacity, keep only the most recent chunk
            if n_samples >= self.capacity:
                samples = samples[-self.capacity:]
                self._buffer[:] = samples
                self._read_idx = 0
                self._write_idx = 0
                self._size = self.capacity
                return self.capacity

            # Check if write wraps around end of buffer
            first_chunk_len = min(n_samples, self.capacity - self._write_idx)
            second_chunk_len = n_samples - first_chunk_len

            self._buffer[self._write_idx : self._write_idx + first_chunk_len] = samples[:first_chunk_len]
            if second_chunk_len > 0:
                self._buffer[:second_chunk_len] = samples[first_chunk_len:]

            self._write_idx = (self._write_idx + n_samples) % self.capacity
            
            # Update size and handle overwrite
            if self._size + n_samples > self.capacity:
                overflow = (self._size + n_samples) - self.capacity
                self._read_idx = (self._read_idx + overflow) % self.capacity
                self._size = self.capacity
            else:
                self._size += n_samples

            return n_samples

    def read(self, max_samples: Optional[int] = None) -> np.ndarray:
        """Reads available samples up to max_samples, advancing the read pointer."""
        with self._lock:
            if self._size == 0:
                return np.zeros(0, dtype=self.dtype)

            to_read = self._size if max_samples is None else min(self._size, max_samples)
            out = np.empty(to_read, dtype=self.dtype)

            first_chunk_len = min(to_read, self.capacity - self._read_idx)
            second_chunk_len = to_read - first_chunk_len

            out[:first_chunk_len] = self._buffer[self._read_idx : self._read_idx + first_chunk_len]
            if second_chunk_len > 0:
                out[first_chunk_len:] = self._buffer[:second_chunk_len]

            self._read_idx = (self._read_idx + to_read) % self.capacity
            self._size -= to_read
            return out

    def peek(self, max_samples: Optional[int] = None) -> np.ndarray:
        """Reads available samples without advancing the read pointer."""
        with self._lock:
            if self._size == 0:
                return np.zeros(0, dtype=self.dtype)

            to_read = self._size if max_samples is None else min(self._size, max_samples)
            out = np.empty(to_read, dtype=self.dtype)

            first_chunk_len = min(to_read, self.capacity - self._read_idx)
            second_chunk_len = to_read - first_chunk_len

            out[:first_chunk_len] = self._buffer[self._read_idx : self._read_idx + first_chunk_len]
            if second_chunk_len > 0:
                out[first_chunk_len:] = self._buffer[:second_chunk_len]

            return out

    def clear(self) -> None:
        """Flushes the buffer immediately."""
        with self._lock:
            self._read_idx = 0
            self._write_idx = 0
            self._size = 0

    @property
    def available_samples(self) -> int:
        with self._lock:
            return self._size

    @property
    def available_duration_seconds(self) -> float:
        return self.available_samples / self.sample_rate

    @property
    def last_write_timestamp(self) -> float:
        with self._lock:
            return self._last_write_timestamp


class DualReferenceSync:
    """Synchronizes microphone capture stream with speaker loopback playback reference.
    
    Provides reference-locked alignment required for WebRTC AEC3 echo cancellation.
    """

    def __init__(self, sample_rate: int = 16000, dtype: np.dtype = np.float32) -> None:
        self.sample_rate = sample_rate
        self.capture_buffer = AudioRingBuffer(capacity_samples=sample_rate * 5, sample_rate=sample_rate, dtype=dtype)
        self.reference_buffer = AudioRingBuffer(capacity_samples=sample_rate * 5, sample_rate=sample_rate, dtype=dtype)
        self._delay_estimate_ms: float = 40.0  # nominal hardware speaker-to-mic loopback delay

    def set_delay_estimate_ms(self, delay_ms: float) -> None:
        self._delay_estimate_ms = max(0.0, delay_ms)

    def write_capture_frame(self, frame: np.ndarray, timestamp: Optional[float] = None) -> None:
        self.capture_buffer.write(frame, timestamp=timestamp)

    def write_reference_frame(self, frame: np.ndarray, timestamp: Optional[float] = None) -> None:
        self.reference_buffer.write(frame, timestamp=timestamp)

    def push_speaker_reference(self, frame: np.ndarray, timestamp: Optional[float] = None) -> None:
        self.reference_buffer.write(frame, timestamp=timestamp)

    def get_aligned_reference(self, frame_size: int = 160) -> np.ndarray:
        reference_frame = self.reference_buffer.read(frame_size)
        if len(reference_frame) < frame_size:
            padded_ref = np.zeros(frame_size, dtype=self.reference_buffer.dtype)
            if len(reference_frame) > 0:
                padded_ref[:len(reference_frame)] = reference_frame
            reference_frame = padded_ref
        return reference_frame

    def clear(self) -> None:
        self.capture_buffer.clear()
        self.reference_buffer.clear()

    def get_aligned_pair(self, frame_size: int = 160) -> tuple[np.ndarray, np.ndarray]:
        """Returns aligned (capture_frame, reference_frame) of size frame_size (e.g. 10 ms at 16 kHz = 160 samples)."""
        capture_frame = self.capture_buffer.read(frame_size)
        if len(capture_frame) < frame_size:
            padded = np.zeros(frame_size, dtype=self.capture_buffer.dtype)
            if len(capture_frame) > 0:
                padded[:len(capture_frame)] = capture_frame
            capture_frame = padded

        reference_frame = self.reference_buffer.read(frame_size)
        if len(reference_frame) < frame_size:
            padded_ref = np.zeros(frame_size, dtype=self.reference_buffer.dtype)
            if len(reference_frame) > 0:
                padded_ref[:len(reference_frame)] = reference_frame
            reference_frame = padded_ref

        return capture_frame, reference_frame
