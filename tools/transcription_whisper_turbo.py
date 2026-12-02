"""Offline Whisper Large-v3-Turbo STT (99+ languages) via sherpa-onnx.

The ``Studio Realistic`` speech pack pairs Audio8 TTS with Whisper Large-v3-Turbo
INT8: ``large-v3-turbo-encoder.int8.onnx`` + ``large-v3-turbo-decoder.int8.onnx``
+ ``tokens.txt`` run through ``sherpa_onnx.OfflineRecognizer`` with
``OfflineWhisperModelConfig``. Turbo is ~800MB on disk / ~1.1GB resident and
decodes roughly 6x faster than Large-v3 at the same accuracy, which is what
makes a local, offline, multilingual default practical.

Weights live in ``<BEAM_HOME>/cache/models/whisper-turbo/``. Missing weights
raise :class:`WhisperTurboWeightsRequiredError` (pack
``whisper-large-v3-turbo-int8``) so the tool envelope can point at the
downloader.

The pack also ships an *optional* live-streaming recognizer (Zipformer
``sherpa-onnx-streaming-zipformer-en-2023-06-26``) under
``<BEAM_HOME>/cache/models/zipformer-streaming/``; :class:`ZipformerStreamingRecognizer`
wraps ``OnlineRecognizer`` without making it a dependency of the offline path.
"""

from __future__ import annotations

import gc
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from tools.transcription_sensevoice import load_audio_float32
from tools.vad_sherpa import pcm_bytes_to_float32

logger = logging.getLogger("tools.transcription_tools")

MODEL_PACK_ID = "whisper-large-v3-turbo-int8"
DEFAULT_WHISPER_TURBO_MODEL = "whisper-turbo"
WHISPER_TURBO_SAMPLE_RATE = 16000
WHISPER_TURBO_FEATURE_DIM = 80
# Footprint estimates for the Studio Realistic pack benchmark (MiB).
MODEL_SIZE_MB = 800
RESIDENT_RAM_MB = 1100

_ENCODER_CANDIDATES = (
    "large-v3-turbo-encoder.int8.onnx",
    "large-v3-turbo-encoder.onnx",
    "encoder.int8.onnx",
    "encoder.onnx",
)
_DECODER_CANDIDATES = (
    "large-v3-turbo-decoder.int8.onnx",
    "large-v3-turbo-decoder.onnx",
    "decoder.int8.onnx",
    "decoder.onnx",
)
_TOKENS_NAME = "tokens.txt"

# Whisper language codes are ISO-639-1; a few common names are mapped so a
# ``stt.language: english`` hint does not fall back to auto-detect.
_LANGUAGE_ALIASES = {
    "auto": "",
    "detect": "",
    "english": "en",
    "chinese": "zh",
    "japanese": "ja",
    "korean": "ko",
    "spanish": "es",
    "french": "fr",
    "german": "de",
    "italian": "it",
    "portuguese": "pt",
    "russian": "ru",
    "arabic": "ar",
    "hindi": "hi",
}

# Zipformer live-streaming pack (optional).
ZIPFORMER_PACK_ID = "sherpa-onnx-streaming-zipformer-en-2023-06-26"
STREAMING_SAMPLE_RATE = 16000
_ZIPFORMER_ENCODER_CANDIDATES = (
    "encoder-epoch-99-avg-1.int8.onnx",
    "encoder-epoch-99-avg-1.onnx",
    "encoder.int8.onnx",
    "encoder.onnx",
)
_ZIPFORMER_DECODER_CANDIDATES = (
    "decoder-epoch-99-avg-1.int8.onnx",
    "decoder-epoch-99-avg-1.onnx",
    "decoder.int8.onnx",
    "decoder.onnx",
)
_ZIPFORMER_JOINER_CANDIDATES = (
    "joiner-epoch-99-avg-1.int8.onnx",
    "joiner-epoch-99-avg-1.onnx",
    "joiner.int8.onnx",
    "joiner.onnx",
)


class WhisperTurboWeightsRequiredError(RuntimeError):
    """Whisper Large-v3-Turbo weights are absent; carries pack coordinates."""

    def __init__(
        self,
        pack_id: str = MODEL_PACK_ID,
        models_dir: Optional[str] = None,
        missing: Optional[tuple[str, ...] | list[str]] = None,
        message: Optional[str] = None,
    ) -> None:
        self.pack_id = pack_id
        self.models_dir = str(models_dir) if models_dir else ""
        self.missing: tuple[str, ...] = tuple(missing or ())
        missing_txt = ", ".join(self.missing) if self.missing else "model weights"
        expected = f" in {self.models_dir}" if self.models_dir else ""
        default = (
            f"Whisper Turbo model pack '{self.pack_id}' is not installed; "
            f"missing {missing_txt}{expected}. "
            "Download the Whisper Large-v3-Turbo INT8 pack "
            "(large-v3-turbo-encoder.int8.onnx, large-v3-turbo-decoder.int8.onnx, "
            "tokens.txt) and place it in the Whisper Turbo cache directory."
        )
        super().__init__(message or default)

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": "model_download_required",
            "pack_id": self.pack_id,
            "models_dir": self.models_dir,
            "missing": list(self.missing),
            "message": str(self),
        }


# --- Model-path resolution (pure, no sherpa import) -------------------------


@dataclass(frozen=True)
class WhisperTurboModelPaths:
    models_dir: Path
    encoder: Path
    decoder: Path
    tokens: Path
    missing: tuple[str, ...] = ()

    @property
    def is_complete(self) -> bool:
        return not self.missing


def _expand_config_path(value: Any) -> Optional[Path]:
    if not value or not isinstance(value, str):
        return None
    return Path(value).expanduser()


def get_whisper_turbo_models_dir(config: Optional[dict[str, Any]] = None) -> Path:
    """Cache dir for Whisper Turbo weights (``<BEAM_HOME>/cache/models/whisper-turbo``)."""
    if isinstance(config, dict):
        for key in ("models_dir", "model_dir", "dir", "data_dir"):
            candidate = _expand_config_path(config.get(key))
            if candidate is not None:
                return candidate
    from beam_constants import get_beam_home

    return get_beam_home() / "cache" / "models" / "whisper-turbo"


def _first_existing(root: Path, names: tuple[str, ...]) -> Optional[Path]:
    for name in names:
        candidate = root / name
        if candidate.is_file():
            return candidate
    return None


def resolve_whisper_turbo_model_paths(models_dir: str | Path) -> WhisperTurboModelPaths:
    """Resolve the INT8 encoder/decoder + tokens under *models_dir*; never raises."""
    root = Path(models_dir).expanduser()
    encoder = _first_existing(root, _ENCODER_CANDIDATES)
    decoder = _first_existing(root, _DECODER_CANDIDATES)
    tokens = root / _TOKENS_NAME
    missing: list[str] = []
    if encoder is None:
        encoder = root / _ENCODER_CANDIDATES[0]
        missing.append(_ENCODER_CANDIDATES[0])
    if decoder is None:
        decoder = root / _DECODER_CANDIDATES[0]
        missing.append(_DECODER_CANDIDATES[0])
    if not tokens.is_file():
        missing.append(_TOKENS_NAME)
    return WhisperTurboModelPaths(
        models_dir=root, encoder=encoder, decoder=decoder, tokens=tokens,
        missing=tuple(missing))


def ensure_whisper_turbo_model_paths(models_dir: str | Path) -> WhisperTurboModelPaths:
    paths = resolve_whisper_turbo_model_paths(models_dir)
    if not paths.is_complete:
        raise WhisperTurboWeightsRequiredError(
            pack_id=MODEL_PACK_ID, models_dir=str(paths.models_dir), missing=paths.missing)
    return paths


def normalize_whisper_turbo_language(language: Optional[str]) -> str:
    """Map a user/hook language hint to a Whisper language code (``""`` = auto)."""
    if not language or not isinstance(language, str):
        return ""
    raw = language.strip().lower()
    if raw in _LANGUAGE_ALIASES:
        return _LANGUAGE_ALIASES[raw]
    folded = raw.replace("_", "-").split("-", 1)[0]
    if folded in _LANGUAGE_ALIASES:
        return _LANGUAGE_ALIASES[folded]
    if folded.isascii() and folded.isalpha() and 2 <= len(folded) <= 3:
        return folded
    return ""


def normalize_whisper_task(task: Optional[str]) -> str:
    """``transcribe`` (default) or ``translate``; anything else falls back."""
    value = str(task or "").strip().lower()
    return "translate" if value == "translate" else "transcribe"


# --- Recognizer (cached singleton, sherpa imported lazily) ------------------


def _import_sherpa_onnx() -> Any:
    try:
        import sherpa_onnx

        return sherpa_onnx
    except ImportError as exc:
        raise RuntimeError(
            "sherpa-onnx is not installed; install the wake-sherpa extra "
            "(sherpa-onnx==1.13.8) to enable offline Whisper Large-v3-Turbo STT"
        ) from exc


def build_whisper_turbo_recognizer(
    paths: WhisperTurboModelPaths,
    sherpa_onnx: Any,
    *,
    language: Optional[str] = None,
    task: Optional[str] = None,
    num_threads: int = 4,
    provider: str = "cpu",
) -> Any:
    """Build the ``OfflineRecognizer`` for Whisper Large-v3-Turbo from resolved paths."""
    whisper_cfg = sherpa_onnx.OfflineWhisperModelConfig(
        encoder=str(paths.encoder),
        decoder=str(paths.decoder),
        language=normalize_whisper_turbo_language(language),
        task=normalize_whisper_task(task),
        tail_paddings=-1,
        enable_token_timestamps=False,
        enable_segment_timestamps=False,
    )
    model_cfg = sherpa_onnx.OfflineModelConfig(
        whisper=whisper_cfg,
        tokens=str(paths.tokens),
        num_threads=int(num_threads) if num_threads else 1,
        provider=provider or "cpu",
    )
    feat_cfg = sherpa_onnx.FeatureExtractorConfig(
        sampling_rate=WHISPER_TURBO_SAMPLE_RATE, feature_dim=WHISPER_TURBO_FEATURE_DIM)
    rec_cfg = sherpa_onnx.OfflineRecognizerConfig(feat_config=feat_cfg, model_config=model_cfg)
    return sherpa_onnx.OfflineRecognizer(rec_cfg)


def parse_whisper_turbo_result(stream: Any) -> dict[str, Any]:
    """``{"text", "language"}`` from a decoded sherpa-onnx stream (best-effort)."""
    result = getattr(stream, "result", None)
    if result is None:
        text = stream if isinstance(stream, str) else getattr(stream, "text", "")
        return {"text": str(text or "").strip(), "language": "auto"}
    text = getattr(result, "text", None)
    if text is None:
        text = str(result)
    detected = (
        getattr(result, "lang", None)
        or getattr(result, "language", None)
        or getattr(stream, "language", None)
    )
    return {
        "text": str(text or "").strip(),
        "language": str(detected) if detected else "auto",
    }


class WhisperTurboRecognizer:
    """Cached Whisper Large-v3-Turbo recognizer (single resident session)."""

    def __init__(
        self,
        config: Optional[dict[str, Any]] = None,
        models_dir: Optional[str | Path] = None,
        language: Optional[str] = None,
        task: Optional[str] = None,
        num_threads: int = 4,
    ) -> None:
        self._config: dict[str, Any] = dict(config) if isinstance(config, dict) else {}
        self._models_dir_override: Optional[Path] = (
            Path(models_dir).expanduser() if models_dir else None)
        self._language = normalize_whisper_turbo_language(language or self._config_language())
        self._task = normalize_whisper_task(task or self._config_task())
        self._num_threads = int(num_threads) if num_threads else 4
        self._recognizer: Any = None
        self._lock = threading.RLock()

    def _config_language(self) -> Optional[str]:
        raw = self._config.get("language") if isinstance(self._config, dict) else None
        return raw if isinstance(raw, str) else None

    def _config_task(self) -> Optional[str]:
        raw = self._config.get("task") if isinstance(self._config, dict) else None
        return raw if isinstance(raw, str) else None

    def _models_dir(self) -> Path:
        if self._models_dir_override is not None:
            return self._models_dir_override
        return get_whisper_turbo_models_dir(self._config or None)

    def _get_recognizer(self) -> Any:
        paths = ensure_whisper_turbo_model_paths(self._models_dir())
        sherpa = _import_sherpa_onnx()
        with self._lock:
            if self._recognizer is not None:
                return self._recognizer
            self._recognizer = build_whisper_turbo_recognizer(
                paths, sherpa, language=self._language, task=self._task,
                num_threads=self._num_threads)
            return self._recognizer

    def warm(self) -> None:
        try:
            self._get_recognizer()
            logger.info("Whisper Large-v3-Turbo warmed (pack %s)", MODEL_PACK_ID)
        except Exception as exc:
            logger.debug("Whisper Turbo warm-up skipped: %s", exc)

    def release(self) -> None:
        with self._lock:
            self._recognizer = None
        gc.collect()

    def is_available(self) -> bool:
        try:
            _import_sherpa_onnx()
            return resolve_whisper_turbo_model_paths(self._models_dir()).is_complete
        except Exception:
            return False

    def transcribe(self, file_path: str, *, language: Optional[str] = None) -> dict[str, Any]:
        """Transcribe *file_path* -> ``{"text", "language"}``."""
        if language:
            self._language = normalize_whisper_turbo_language(language)
        recognizer = self._get_recognizer()
        samples = load_audio_float32(file_path, target_rate=WHISPER_TURBO_SAMPLE_RATE)
        try:
            stream = recognizer.create_stream()
            stream.accept_waveform(WHISPER_TURBO_SAMPLE_RATE, samples)
            recognizer.decode_stream(stream)
            return parse_whisper_turbo_result(stream)
        except Exception as exc:
            logger.warning("Whisper Turbo decode failed for %s: %s", file_path, exc)
            return {"text": "", "language": "auto", "error": str(exc)}


_recognizer_cache: dict[str, WhisperTurboRecognizer] = {}
_cache_lock = threading.Lock()


def get_whisper_turbo_recognizer(
    config: Optional[dict[str, Any]] = None,
    models_dir: Optional[str | Path] = None,
) -> WhisperTurboRecognizer:
    """Process-wide cached recognizer (bounded: one entry per models dir)."""
    key = str(Path(models_dir).expanduser()) if models_dir else str(get_whisper_turbo_models_dir(config or {}))
    with _cache_lock:
        if key not in _recognizer_cache:
            _recognizer_cache[key] = WhisperTurboRecognizer(config=config, models_dir=models_dir)
        return _recognizer_cache[key]


def release_whisper_turbo_recognizers() -> int:
    with _cache_lock:
        count = len(_recognizer_cache)
        recognizers = list(_recognizer_cache.values())
        _recognizer_cache.clear()
    for recognizer in recognizers:
        try:
            recognizer.release()
        except Exception:
            pass
    return count


# --- Optional Zipformer live streaming --------------------------------------


class ZipformerWeightsRequiredError(RuntimeError):
    """Zipformer streaming weights are absent; carries pack coordinates."""

    def __init__(
        self,
        pack_id: str = ZIPFORMER_PACK_ID,
        models_dir: Optional[str] = None,
        missing: Optional[tuple[str, ...] | list[str]] = None,
    ) -> None:
        self.pack_id = pack_id
        self.models_dir = str(models_dir) if models_dir else ""
        self.missing: tuple[str, ...] = tuple(missing or ())
        missing_txt = ", ".join(self.missing) if self.missing else "model weights"
        expected = f" in {self.models_dir}" if self.models_dir else ""
        super().__init__(
            f"Streaming model pack '{self.pack_id}' is not installed; "
            f"missing {missing_txt}{expected}.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": "model_download_required",
            "pack_id": self.pack_id,
            "models_dir": self.models_dir,
            "missing": list(self.missing),
            "message": str(self),
        }


@dataclass(frozen=True)
class ZipformerModelPaths:
    models_dir: Path
    encoder: Path
    decoder: Path
    joiner: Path
    tokens: Path
    missing: tuple[str, ...] = ()

    @property
    def is_complete(self) -> bool:
        return not self.missing


def get_zipformer_models_dir(config: Optional[dict[str, Any]] = None) -> Path:
    """Cache dir for the optional streaming Zipformer pack."""
    if isinstance(config, dict):
        for key in ("streaming_models_dir", "models_dir", "model_dir", "dir"):
            candidate = _expand_config_path(config.get(key))
            if candidate is not None:
                return candidate
    from beam_constants import get_beam_home

    return get_beam_home() / "cache" / "models" / "zipformer-streaming"


def resolve_zipformer_model_paths(models_dir: str | Path) -> ZipformerModelPaths:
    root = Path(models_dir).expanduser()
    encoder = _first_existing(root, _ZIPFORMER_ENCODER_CANDIDATES)
    decoder = _first_existing(root, _ZIPFORMER_DECODER_CANDIDATES)
    joiner = _first_existing(root, _ZIPFORMER_JOINER_CANDIDATES)
    tokens = root / _TOKENS_NAME
    missing: list[str] = []
    for found, canonical in (
        (encoder, _ZIPFORMER_ENCODER_CANDIDATES[0]),
        (decoder, _ZIPFORMER_DECODER_CANDIDATES[0]),
        (joiner, _ZIPFORMER_JOINER_CANDIDATES[0]),
    ):
        if found is None:
            missing.append(canonical)
    if not tokens.is_file():
        missing.append(_TOKENS_NAME)
    return ZipformerModelPaths(
        models_dir=root,
        encoder=encoder or root / _ZIPFORMER_ENCODER_CANDIDATES[0],
        decoder=decoder or root / _ZIPFORMER_DECODER_CANDIDATES[0],
        joiner=joiner or root / _ZIPFORMER_JOINER_CANDIDATES[0],
        tokens=tokens,
        missing=tuple(missing),
    )


def ensure_zipformer_model_paths(models_dir: str | Path) -> ZipformerModelPaths:
    paths = resolve_zipformer_model_paths(models_dir)
    if not paths.is_complete:
        raise ZipformerWeightsRequiredError(
            pack_id=ZIPFORMER_PACK_ID, models_dir=str(paths.models_dir), missing=paths.missing)
    return paths


def build_streaming_recognizer(
    paths: ZipformerModelPaths,
    sherpa_onnx: Any,
    *,
    num_threads: int = 2,
    provider: str = "cpu",
    decoding_method: str = "greedy_search",
) -> Any:
    """Build the ``OnlineRecognizer`` for the Zipformer transducer pack."""
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(paths.tokens),
        encoder=str(paths.encoder),
        decoder=str(paths.decoder),
        joiner=str(paths.joiner),
        num_threads=int(num_threads) if num_threads else 1,
        sample_rate=STREAMING_SAMPLE_RATE,
        feature_dim=80,
        decoding_method=decoding_method,
        provider=provider or "cpu",
    )


class ZipformerStreamingRecognizer:
    """Thin ``OnlineRecognizer`` wrapper for live partial transcripts."""

    def __init__(
        self,
        config: Optional[dict[str, Any]] = None,
        models_dir: Optional[str | Path] = None,
        num_threads: int = 2,
    ) -> None:
        self._config: dict[str, Any] = dict(config) if isinstance(config, dict) else {}
        self._models_dir_override: Optional[Path] = (
            Path(models_dir).expanduser() if models_dir else None)
        self._num_threads = int(num_threads) if num_threads else 2
        self._recognizer: Any = None
        self._lock = threading.RLock()

    def _models_dir(self) -> Path:
        if self._models_dir_override is not None:
            return self._models_dir_override
        return get_zipformer_models_dir(self._config or None)

    def _get_recognizer(self) -> Any:
        paths = ensure_zipformer_model_paths(self._models_dir())
        sherpa = _import_sherpa_onnx()
        with self._lock:
            if self._recognizer is None:
                self._recognizer = build_streaming_recognizer(
                    paths, sherpa, num_threads=self._num_threads)
            return self._recognizer

    def warm(self) -> None:
        try:
            self._get_recognizer()
            logger.info("Zipformer streaming warmed (pack %s)", ZIPFORMER_PACK_ID)
        except Exception as exc:
            logger.debug("Zipformer warm-up skipped: %s", exc)

    def release(self) -> None:
        with self._lock:
            self._recognizer = None
        gc.collect()

    def is_available(self) -> bool:
        try:
            _import_sherpa_onnx()
            return resolve_zipformer_model_paths(self._models_dir()).is_complete
        except Exception:
            return False

    def create_stream(self) -> Any:
        return self._get_recognizer().create_stream()

    def accept_pcm(self, stream: Any, pcm16: bytes) -> str:
        """Feed int16 LE PCM; return the partial transcript so far."""
        recognizer = self._get_recognizer()
        stream.accept_waveform(STREAMING_SAMPLE_RATE, pcm_bytes_to_float32(pcm16))
        while recognizer.is_ready(stream):
            recognizer.decode_stream(stream)
        return str(recognizer.get_result(stream) or "").strip()

    def finalize(self, stream: Any) -> str:
        """Flush trailing audio and return the final transcript."""
        recognizer = self._get_recognizer()
        stream.accept_waveform(
            STREAMING_SAMPLE_RATE, [0.0] * int(0.3 * STREAMING_SAMPLE_RATE))
        stream.input_finished()
        while recognizer.is_ready(stream):
            recognizer.decode_stream(stream)
        return str(recognizer.get_result(stream) or "").strip()
