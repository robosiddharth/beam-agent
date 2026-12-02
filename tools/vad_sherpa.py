"""Streaming Voice Activity Detection (VAD) via sherpa-onnx Silero VAD.

``SherpaVAD`` wraps ``sherpa_onnx.VoiceActivityDetector`` with
``SileroVadModelConfig`` (16kHz, window 512, threshold 0.5) for streaming
speech-boundary events. Feed raw PCM chunks with :meth:`SherpaVAD.feed_pcm`;
speech-start / speech-end transitions fire :meth:`SherpaVAD.on_speech_start`
/ :meth:`SherpaVAD.on_speech_end` (subclass or pass callables).

Weights live in ``<BEAM_HOME>/cache/models/vad/silero_vad.onnx`` (or
``cache/models/silero-vad/``) unless overridden via ``model``/``models_dir``.
"""

from __future__ import annotations

import logging
import struct
import threading
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger("tools.transcription_tools")

VAD_SAMPLE_RATE = 16000
VAD_WINDOW_SIZE = 512
VAD_THRESHOLD = 0.5
# Footprint estimate for the Studio Realistic pack benchmark (MiB): the Silero
# graph plus the detector's ring buffer.
RESIDENT_RAM_MB = 50

_SileroSpeechStart = Callable[[], None]
_SileroSpeechEnd = Callable[[], None]


def _import_sherpa_onnx() -> Any:
    try:
        import sherpa_onnx

        return sherpa_onnx
    except ImportError as exc:
        raise RuntimeError(
            "sherpa-onnx is not installed; install the wake-sherpa extra "
            "(sherpa-onnx==1.13.8) to enable sherpa-onnx VAD"
        ) from exc


def _expand_config_path(value: Any) -> Optional[Path]:
    if not value or not isinstance(value, str):
        return None
    return Path(value).expanduser()


def get_vad_models_dir(config: Optional[dict[str, Any]] = None) -> Path:
    """Cache dir for Silero VAD weights (``<BEAM_HOME>/cache/models/vad``)."""
    if isinstance(config, dict):
        for key in ("models_dir", "model_dir", "dir", "data_dir"):
            candidate = _expand_config_path(config.get(key))
            if candidate is not None:
                return candidate
        model = _expand_config_path(config.get("model") or config.get("model_path"))
        if model is not None and model.suffix.lower() == ".onnx":
            return model.parent
    from beam_constants import get_beam_home

    return get_beam_home() / "cache" / "models" / "vad"


def resolve_vad_model_path(
    model: Optional[str | Path] = None,
    config: Optional[dict[str, Any]] = None,
) -> Path:
    """Resolve the Silero VAD ONNX path; raises FileNotFoundError when absent."""
    if model:
        candidate = Path(str(model)).expanduser()
        if candidate.is_file():
            return candidate
        raise FileNotFoundError(f"Silero VAD model not found: {candidate}")
    if isinstance(config, dict):
        configured = _expand_config_path(config.get("model") or config.get("model_path"))
        if configured is not None:
            if configured.is_file():
                return configured
            raise FileNotFoundError(f"Silero VAD model not found: {configured}")
    root = get_vad_models_dir(config)
    for name in ("silero_vad.onnx", "silero_vad_v5.onnx", "model.onnx"):
        candidate = root / name
        if candidate.is_file():
            return candidate
    # Legacy layout kept for older downloads.
    legacy = get_vad_models_dir()
    if legacy != root:
        for name in ("silero_vad.onnx", "silero_vad_v5.onnx", "model.onnx"):
            candidate = legacy / name
            if candidate.is_file():
                return candidate
    raise FileNotFoundError(
        f"Silero VAD model not found in {root} (expected silero_vad.onnx). "
        "Download Silero VAD (e.g. R4kSo1997/sherpa-onnx-silero-vad-v5) and place silero_vad.onnx "
        "in <BEAM_HOME>/cache/models/vad/."
    )


def build_vad_config(
    sherpa_onnx: Any,
    model_path: str | Path,
    *,
    sample_rate: int = VAD_SAMPLE_RATE,
    window_size: int = VAD_WINDOW_SIZE,
    threshold: float = VAD_THRESHOLD,
    min_speech_duration: float = 0.25,
    min_silence_duration: float = 0.5,
    max_speech_duration: float = 20.0,
    num_threads: int = 1,
    provider: str = "cpu",
) -> Any:
    """Build the sherpa-onnx ``VadModelConfig`` for Silero VAD."""
    silero = sherpa_onnx.SileroVadModelConfig(
        model=str(model_path),
        threshold=float(threshold),
        window_size=int(window_size),
        min_speech_duration=float(min_speech_duration),
        min_silence_duration=float(min_silence_duration),
        max_speech_duration=float(max_speech_duration),
    )
    return sherpa_onnx.VadModelConfig(
        sample_rate=int(sample_rate),
        silero_vad=silero,
        num_threads=int(num_threads) if num_threads else 1,
        provider=provider or "cpu",
    )


def pcm_bytes_to_float32(pcm: bytes | bytearray | memoryview) -> list[float]:
    """Int16-LE PCM bytes -> mono float32 samples in [-1, 1]."""
    raw = bytes(pcm)
    count = len(raw) // 2
    if count == 0:
        return []
    shorts = struct.unpack(f"<{count}h", raw[: count * 2])
    return [v / 32767.0 for v in shorts]


class SherpaVAD:
    """Streaming Silero VAD (16kHz) with speech-start/end callbacks.

    Args:
        model: Optional explicit ONNX path; when None the cache is probed.
        on_speech_start/on_speech_end: Optional callbacks (also overridable
            by subclassing :meth:`on_speech_start`/:meth:`on_speech_end`).
        sample_rate: Must be 16000 (Silero VAD training rate); other rates
            raise ValueError (resample before feeding).
    """

    def __init__(
        self,
        model: Optional[str | Path] = None,
        *,
        on_speech_start: Optional[Callable[[], None]] = None,
        on_speech_end: Optional[Callable[[], None]] = None,
        sample_rate: int = VAD_SAMPLE_RATE,
        window_size: int = VAD_WINDOW_SIZE,
        threshold: float = VAD_THRESHOLD,
        config: Optional[dict[str, Any]] = None,
        buffer_size_seconds: float = 60.0,
    ) -> None:
        if int(sample_rate) != VAD_SAMPLE_RATE:
            raise ValueError(f"SherpaVAD requires {VAD_SAMPLE_RATE} Hz input, got {sample_rate}")
        if int(window_size) <= 0:
            raise ValueError(f"window_size must be > 0, got {window_size}")
        if not 0.0 <= float(threshold) <= 1.0:
            raise ValueError(f"threshold must be in [0, 1], got {threshold}")
        self.sample_rate = int(sample_rate)
        self.window_size = int(window_size)
        self.threshold = float(threshold)
        self._model_path = resolve_vad_model_path(model, config)
        self._on_speech_start_cb = on_speech_start
        self._on_speech_end_cb = on_speech_end
        self._buffer_size_seconds = float(buffer_size_seconds)
        self._config = dict(config) if isinstance(config, dict) else {}
        self._lock = threading.RLock()
        self._speaking = False
        self._detector: Any = None

    # -- events (override or configure) -----------------------------------
    def on_speech_start(self) -> None:
        if self._on_speech_start_cb is not None:
            self._on_speech_start_cb()

    def on_speech_end(self) -> None:
        if self._on_speech_end_cb is not None:
            self._on_speech_end_cb()

    def set_callbacks(
        self,
        *,
        on_speech_start: Optional[Callable[[], None]] = None,
        on_speech_end: Optional[Callable[[], None]] = None,
    ) -> None:
        if on_speech_start is not None:
            self._on_speech_start_cb = on_speech_start
        if on_speech_end is not None:
            self._on_speech_end_cb = on_speech_end

    # -- lifecycle ---------------------------------------------------------
    def _get_detector(self) -> Any:
        with self._lock:
            if self._detector is not None:
                return self._detector
            sherpa = _import_sherpa_onnx()
            vad_cfg = build_vad_config(
                sherpa, self._model_path, sample_rate=self.sample_rate,
                window_size=self.window_size, threshold=self.threshold,
                min_speech_duration=float(self._config.get("min_speech_duration", 0.25)),
                min_silence_duration=float(self._config.get("min_silence_duration", 0.5)),
                max_speech_duration=float(self._config.get("max_speech_duration", 20.0)),
                num_threads=int(self._config.get("num_threads", 1) or 1),
                provider=str(self._config.get("provider", "cpu") or "cpu"),
            )
            self._detector = sherpa.VoiceActivityDetector(vad_cfg, self._buffer_size_seconds)
            return self._detector

    def is_available(self) -> bool:
        try:
            _import_sherpa_onnx()
            resolve_vad_model_path(None, self._config or None)
            return True
        except Exception:
            return False

    def warm(self) -> None:
        try:
            self._get_detector()
        except Exception as exc:
            logger.debug("Sherpa VAD warm-up skipped: %s", exc)

    def release(self) -> None:
        with self._lock:
            self._detector = None
            self._speaking = False

    # -- streaming ---------------------------------------------------------
    @property
    def is_speech_detected(self) -> bool:
        return self._speaking

    @property
    def model_path(self) -> Path:
        return self._model_path

    def _to_float_samples(self, chunk: Any) -> list[float]:
        if isinstance(chunk, (bytes, bytearray, memoryview)):
            return pcm_bytes_to_float32(chunk)
        if hasattr(chunk, "tolist"):  # numpy arrays without importing numpy here
            chunk = chunk.tolist()
        return [float(v) for v in list(chunk)]

    def feed_pcm(self, chunk: Any) -> bool:
        """Feed a PCM chunk (int16-LE bytes or float samples) and return speaking state.

        Fires :meth:`on_speech_start` on silence->speech and
        :meth:`on_speech_end` on speech->silence transitions.
        """
        samples = self._to_float_samples(chunk)
        if not samples:
            return self._speaking
        detector = self._get_detector()
        with self._lock:
            try:
                detector.accept_waveform(samples)
            except TypeError:
                # Fakes in tests may only accept positional lists; accept_waveform already allows that.
                detector.accept_waveform(samples)
            except Exception as e:
                logger.debug("VAD accept_waveform error: %s", e)
                return self._speaking
            now = bool(detector.is_speech_detected())
            if now and not self._speaking:
                self._speaking = True
                try:
                    self.on_speech_start()
                except Exception:
                    logger.debug("VAD on_speech_start callback raised", exc_info=True)
            elif not now and self._speaking:
                self._speaking = False
                try:
                    self.on_speech_end()
                except Exception:
                    logger.debug("VAD on_speech_end callback raised", exc_info=True)
            return self._speaking

    def feed_float_samples(self, samples: Any) -> bool:
        """Feed float32 samples (alias kept for explicit sample-rate callers)."""
        return self.feed_pcm(samples)

    def flush(self) -> None:
        """Finalize buffered audio (speech-end fires if still speaking)."""
        with self._lock:
            if self._detector is None:
                return
            try:
                self._detector.flush()
            except Exception:
                pass
            if self._speaking:
                self._speaking = False
                try:
                    self.on_speech_end()
                except Exception:
                    logger.debug("VAD on_speech_end callback raised", exc_info=True)

    def reset(self) -> None:
        with self._lock:
            self._speaking = False
            if self._detector is not None:
                try:
                    self._detector.reset()
                except Exception:
                    self._detector = None

    def pop_speech_segments(self) -> list[Any]:
        """Drain completed speech segments (raw sherpa objects) in order."""
        with self._lock:
            if self._detector is None:
                return []
            segments: list[Any] = []
            try:
                while not self._detector.empty():
                    segments.append(self._detector.front)
                    self._detector.pop()
            except Exception as e:
                logger.debug("Error draining VAD segments: %s", e)
            return segments
