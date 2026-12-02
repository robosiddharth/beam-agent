"""Offline SenseVoiceSmall STT (emotional & audio-event aware) via sherpa-onnx.

SenseVoiceSmall INT8 (``model.int8.onnx``, ``tokens.txt``) runs through
``sherpa_onnx.OfflineRecognizer`` with ``OfflineSenseVoiceModelConfig`` and
emits special tokens inline with the transcript: emotion
(``<|HAPPY|>``/``<|SAD|>``/``<|ANGRY|>``/``<|NEUTRAL|>``) and audio events
(``<|APPLAUSE|>``/``<|LAUGHTER|>``) plus a language token
(``<|en|>``/``<|zh|>``/``<|ja|>``/``<|ko|>``/``<|yue|>``/``<|auto|>``).
:func:`parse_sensevoice_text` strips those tokens into a clean dict::

    {"text": ..., "emotion": ..., "events": [...], "language": ...}

Weights live in ``<BEAM_HOME>/cache/models/sensevoice/``. Missing weights
raise :class:`SenseVoiceWeightsRequiredError` (pack ``sensevoice-small-int8``)
so the tool envelope can point at the downloader.
"""

from __future__ import annotations

import gc
import logging
import math
import re
import struct
import threading
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("tools.transcription_tools")

MODEL_PACK_ID = "sensevoice-small-int8"
DEFAULT_SENSEVOICE_MODEL = "sensevoice"
SENSEVOICE_SAMPLE_RATE = 16000
SENSEVOICE_FEATURE_DIM = 80

# SenseVoice special-token vocabulary.
EMOTION_TAGS: dict[str, str] = {
    "HAPPY": "happy",
    "SAD": "sad",
    "ANGRY": "angry",
    "NEUTRAL": "neutral",
}
EVENT_TAGS: dict[str, str] = {
    "APPLAUSE": "applause",
    "LAUGHTER": "laughter",
}
SENSEVOICE_LANGUAGES = frozenset({"auto", "zh", "en", "ja", "ko", "yue"})

# Whisper-style codes -> SenseVoice language (None = auto-detect).
_LANGUAGE_ALIASES: dict[str, str] = {
    "auto": "auto",
    "en": "en",
    "zh": "zh",
    "ja": "ja",
    "ko": "ko",
    "yue": "yue",
    "english": "en",
    "chinese": "zh",
    "japanese": "ja",
    "korean": "ko",
}

_TOKEN_RE = re.compile(r"<\|([^|>]+)\|>")


class SenseVoiceWeightsRequiredError(RuntimeError):
    """SenseVoiceSmall weights are absent; carries pack coordinates for the UI."""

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
            f"SenseVoice model pack '{self.pack_id}' is not installed; "
            f"missing {missing_txt}{expected}. "
            "Download the SenseVoiceSmall INT8 pack (model.int8.onnx, tokens.txt) "
            "and place it in the SenseVoice cache directory."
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
class SenseVoiceModelPaths:
    models_dir: Path
    model: Path
    tokens: Path
    missing: tuple[str, ...] = ()

    @property
    def is_complete(self) -> bool:
        return not self.missing


def _expand_config_path(value: Any) -> Optional[Path]:
    if not value or not isinstance(value, str):
        return None
    return Path(value).expanduser()


def get_sensevoice_models_dir(config: Optional[dict[str, Any]] = None) -> Path:
    """Cache dir for SenseVoice weights (``<BEAM_HOME>/cache/models/sensevoice``)."""
    if isinstance(config, dict):
        for key in ("models_dir", "model_dir", "dir", "data_dir"):
            candidate = _expand_config_path(config.get(key))
            if candidate is not None:
                return candidate
    from beam_constants import get_beam_home

    return get_beam_home() / "cache" / "models" / "sensevoice"


def resolve_sensevoice_model_paths(models_dir: str | Path) -> SenseVoiceModelPaths:
    """Resolve ``model.int8.onnx`` (or ``model.onnx`` fallback) + ``tokens.txt``."""
    root = Path(models_dir).expanduser()
    int8 = root / "model.int8.onnx"
    fallback = root / "model.onnx"
    tokens = root / "tokens.txt"
    missing: list[str] = []
    if int8.is_file():
        model = int8
    elif fallback.is_file():
        model = fallback
    else:
        model = int8  # canonical missing name for the error message
        missing.append("model.int8.onnx")
    if not tokens.is_file():
        missing.append("tokens.txt")
    return SenseVoiceModelPaths(models_dir=root, model=model, tokens=tokens, missing=tuple(missing))


def ensure_sensevoice_model_paths(models_dir: str | Path) -> SenseVoiceModelPaths:
    paths = resolve_sensevoice_model_paths(models_dir)
    if not paths.is_complete:
        raise SenseVoiceWeightsRequiredError(
            pack_id=MODEL_PACK_ID, models_dir=str(paths.models_dir), missing=paths.missing)
    return paths


def normalize_sensevoice_language(language: Optional[str]) -> str:
    """Map a user/hook language hint to a sherpa-onnx SenseVoice language."""
    if not language or not isinstance(language, str):
        return "auto"
    folded = language.strip().lower().split("-", 1)[0].split("_", 1)[0]
    return _LANGUAGE_ALIASES.get(folded, "auto")


# --- Raw-text parsing -------------------------------------------------------


def parse_sensevoice_text(raw_text: Optional[str]) -> dict[str, Any]:
    """Parse sherpa-onnx SenseVoice raw output into a clean dict.

    Returns ``{"text", "emotion", "events", "language"}``. Emotion defaults to
    ``"neutral"`` when no emotion tag is present; events is ``[]`` when none;
    language defaults to ``"auto"``. All ``<|...|>`` tokens are removed from
    the transcript text.
    """
    text_in = raw_text or ""
    emotion: Optional[str] = None
    events: list[str] = []
    language = "auto"

    def _collect(match: re.Match[str]) -> str:
        nonlocal emotion, language
        inner = match.group(1).strip()
        upper = inner.upper()
        lower = inner.lower()
        if upper in EMOTION_TAGS:
            if emotion is None:
                emotion = EMOTION_TAGS[upper]
        elif upper in EVENT_TAGS:
            name = EVENT_TAGS[upper]
            if name not in events:
                events.append(name)
        elif lower in SENSEVOICE_LANGUAGES:
            language = lower
        # Any other token (<|Speech|>, <|BGM|>, ...) is dropped from the text.
        return ""

    stripped = _TOKEN_RE.sub(_collect, text_in)
    clean = " ".join(stripped.split()).strip()
    return {
        "text": clean,
        "emotion": emotion or "neutral",
        "events": events,
        "language": language or "auto",
    }


# --- Audio loading (16kHz float32) ------------------------------------------


def _resample_linear(samples: list[float], src_rate: int, dst_rate: int) -> list[float]:
    if src_rate == dst_rate or not samples:
        return samples
    ratio = src_rate / dst_rate
    out_len = max(1, int(len(samples) / ratio))
    out: list[float] = []
    for i in range(out_len):
        pos = i * ratio
        lo = math.floor(pos)
        hi = min(lo + 1, len(samples) - 1)
        frac = pos - lo
        out.append(samples[lo] * (1.0 - frac) + samples[hi] * frac)
    return out


def _read_wav_float32(path: Path) -> tuple[list[float], int]:
    with wave.open(str(path), "rb") as wav:
        n_channels = wav.getnchannels()
        sampwidth = wav.getsampwidth()
        rate = wav.getframerate()
        frames = wav.readframes(wav.getnframes())
    if sampwidth == 2:
        shorts = struct.unpack(f"<{len(frames) // 2}h", frames[: (len(frames) // 2) * 2])
        mono = [
            sum(shorts[i : i + n_channels]) / n_channels / 32767.0
            for i in range(0, len(shorts) - n_channels + 1, n_channels)
        ]
    elif sampwidth == 1:
        mono = [(b - 128) / 128.0 for b in frames]
        mono = [sum(mono[i : i + n_channels]) / n_channels for i in range(0, len(mono) - n_channels + 1, n_channels)]
    elif sampwidth == 4:
        ints = struct.unpack(f"<{len(frames) // 4}i", frames[: (len(frames) // 4) * 4])
        mono = [
            sum(ints[i : i + n_channels]) / n_channels / 2147483647.0
            for i in range(0, len(ints) - n_channels + 1, n_channels)
        ]
    else:
        raise RuntimeError(f"Unsupported WAV sample width {sampwidth * 8} bits for SenseVoice input")
    return mono, rate


def _ffmpeg_convert_to_wav16k(file_path: str) -> str:
    """Convert any audio file to a 16kHz mono WAV tempfile (caller cleans up)."""
    import shutil
    import subprocess
    import tempfile

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        try:
            from tools.transcription_audio import _find_ffmpeg_binary
            ffmpeg = _find_ffmpeg_binary()
        except Exception:
            pass
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required to decode non-WAV audio for SenseVoice")
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    try:
        subprocess.run(
            [ffmpeg, "-y", "-i", file_path, "-ac", "1", "-ar", "16000",
             "-c:a", "pcm_s16le", tmp.name],
            capture_output=True, check=True, timeout=120, stdin=subprocess.DEVNULL)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        Path(tmp.name).unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg SenseVoice decode failed: {exc}") from exc
    return tmp.name


def load_audio_float32(file_path: str, target_rate: int = SENSEVOICE_SAMPLE_RATE) -> list[float]:
    """Load *file_path* as mono float32 samples at *target_rate* (WAV-native, ffmpeg fallback)."""
    path = Path(file_path)
    if path.suffix.lower() == ".wav":
        try:
            samples, rate = _read_wav_float32(path)
            return _resample_linear(samples, rate, target_rate) if rate != target_rate else samples
        except Exception as exc:
            logger.debug("Native WAV read failed for %s, falling back to ffmpeg: %s", file_path, exc)
    wav_tmp = _ffmpeg_convert_to_wav16k(file_path)
    try:
        samples, rate = _read_wav_float32(Path(wav_tmp))
        return _resample_linear(samples, rate, target_rate) if rate != target_rate else samples
    finally:
        Path(wav_tmp).unlink(missing_ok=True)


# --- Recognizer (cached singleton, sherpa imported lazily) ------------------


def _import_sherpa_onnx() -> Any:
    try:
        import sherpa_onnx

        return sherpa_onnx
    except ImportError as exc:
        raise RuntimeError(
            "sherpa-onnx is not installed; install the wake-sherpa extra "
            "(sherpa-onnx==1.13.8) to enable offline SenseVoice STT"
        ) from exc


def build_sensevoice_recognizer(
    paths: SenseVoiceModelPaths,
    sherpa_onnx: Any,
    *,
    language: Optional[str] = None,
    num_threads: int = 2,
    provider: str = "cpu",
) -> Any:
    """Build the ``OfflineRecognizer`` for SenseVoiceSmall from resolved paths."""
    model_cfg = sherpa_onnx.OfflineModelConfig(
        sense_voice=sherpa_onnx.OfflineSenseVoiceModelConfig(
            model=str(paths.model),
            language=normalize_sensevoice_language(language),
            use_itn=False,
        ),
        tokens=str(paths.tokens),
        num_threads=int(num_threads) if num_threads else 1,
        provider=provider or "cpu",
    )
    feat_cfg = sherpa_onnx.FeatureExtractorConfig(
        sampling_rate=SENSEVOICE_SAMPLE_RATE, feature_dim=SENSEVOICE_FEATURE_DIM)
    rec_cfg = sherpa_onnx.OfflineRecognizerConfig(feat_config=feat_cfg, model_config=model_cfg)
    return sherpa_onnx.OfflineRecognizer(rec_cfg)


def _extract_result_text(stream: Any) -> str:
    result = getattr(stream, "result", None)
    if result is None:
        return str(stream or "")
    text = getattr(result, "text", None)
    if text is not None:
        return str(text)
    return str(result)


class SenseVoiceRecognizer:
    """Cached SenseVoiceSmall recognizer (single resident session, lazy load)."""

    def __init__(
        self,
        config: Optional[dict[str, Any]] = None,
        models_dir: Optional[str | Path] = None,
        language: Optional[str] = None,
        num_threads: int = 2,
    ) -> None:
        self._config: dict[str, Any] = dict(config) if isinstance(config, dict) else {}
        self._models_dir_override: Optional[Path] = (
            Path(models_dir).expanduser() if models_dir else None)
        self._language = normalize_sensevoice_language(language or self._config_language())
        self._num_threads = int(num_threads) if num_threads else 2
        self._recognizer: Any = None
        self._lock = threading.RLock()

    def _config_language(self) -> Optional[str]:
        raw = self._config.get("language") if isinstance(self._config, dict) else None
        return raw if isinstance(raw, str) else None

    def _models_dir(self) -> Path:
        if self._models_dir_override is not None:
            return self._models_dir_override
        return get_sensevoice_models_dir(self._config or None)

    def _get_recognizer(self) -> Any:
        paths = ensure_sensevoice_model_paths(self._models_dir())
        sherpa = _import_sherpa_onnx()
        with self._lock:
            if self._recognizer is not None:
                return self._recognizer
            self._recognizer = build_sensevoice_recognizer(
                paths, sherpa, language=self._language, num_threads=self._num_threads)
            return self._recognizer

    def warm(self) -> None:
        try:
            self._get_recognizer()
            logger.info("SenseVoiceSmall warmed (pack %s)", MODEL_PACK_ID)
        except Exception as exc:
            logger.debug("SenseVoice warm-up skipped: %s", exc)

    def release(self) -> None:
        with self._lock:
            self._recognizer = None
        gc.collect()

    def is_available(self) -> bool:
        try:
            _import_sherpa_onnx()
            return resolve_sensevoice_model_paths(self._models_dir()).is_complete
        except Exception:
            return False

    def transcribe(self, file_path: str, *, language: Optional[str] = None) -> dict[str, Any]:
        """Transcribe *file_path* -> ``{"text", "emotion", "events", "language"}``."""
        if language:
            self._language = normalize_sensevoice_language(language)
        recognizer = self._get_recognizer()
        samples = load_audio_float32(file_path)
        stream = recognizer.create_stream()
        stream.accept_waveform(SENSEVOICE_SAMPLE_RATE, samples)
        recognizer.decode_stream(stream)
        raw = _extract_result_text(stream)
        return parse_sensevoice_text(raw)


_recognizer_cache: dict[str, SenseVoiceRecognizer] = {}
_cache_lock = threading.Lock()


def get_sensevoice_recognizer(
    config: Optional[dict[str, Any]] = None,
    models_dir: Optional[str | Path] = None,
) -> SenseVoiceRecognizer:
    """Process-wide cached recognizer (bounded: one entry per models dir)."""
    key = str(Path(models_dir).expanduser()) if models_dir else str(get_sensevoice_models_dir(config or {}))
    with _cache_lock:
        if key not in _recognizer_cache:
            _recognizer_cache[key] = SenseVoiceRecognizer(config=config, models_dir=models_dir)
        return _recognizer_cache[key]


def release_sensevoice_recognizers() -> int:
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
