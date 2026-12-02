"""Offline "Studio Realistic" TTS via Audio8 (sherpa-onnx VITS, ONNX Runtime).

``Edge0/Audio8-TTS-Realistic-Air`` is a VITS-family model that renders human-grade
prosody: sentence-level emotional inflection, natural breathing pauses, and
hesitation instead of the flat cadence of older local vocoders. It runs through
``sherpa_onnx.OfflineTts`` with :class:`OfflineTtsVitsModelConfig` and streams
raw int16 PCM for the speaker path (:attr:`TTSProvider.streams_pcm`).

Weights live in ``<BEAM_HOME>/cache/models/audio8/``::

    model.onnx   tokens.txt   [lexicon.txt]   [espeak-ng-data/]   [dict/]

Only ``model.onnx`` (any ``*.onnx`` fallback) and ``tokens.txt`` are required;
``lexicon.txt`` / ``espeak-ng-data`` / ``dict`` are passed through when the
pack ships them. Missing weights raise :class:`Audio8WeightsRequiredError`
(pack ``audio8-realistic-air``) so the tool surface can point at the
downloader.

Inference is deliberately capped at :data:`MAX_INFERENCE_THREADS` (4) threads:
the realistic pack is the largest local TTS, and an unbounded thread count
would starve the turn loop on small machines. Resident RAM is one loaded
``OfflineTts`` session (~450--650MB with weights); :meth:`release` drops it and
forces a GC pass so the ``tools.tts_tool`` lifecycle lease can bound idle use.
"""

from __future__ import annotations

import gc
import logging
import struct
import threading
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Optional

from agent.tts_provider import DEFAULT_OUTPUT_FORMAT, TTSProvider

logger = logging.getLogger("agent.tts_audio8_realistic")

MODEL_PACK_ID = "audio8-realistic-air"
DEFAULT_AUDIO8_VOICE = "air"
AUDIO8_SAMPLE_RATE = 24000
MAX_INFERENCE_THREADS = 4

# Audio8 ships one "Air" speaker by default; a multi-speaker pack can expose
# more through the same sid table. Order doubles as speaker-id order.
_VOICE_DEFS: tuple[tuple[str, str], ...] = (
    ("air", "Air (Studio Realistic)"),
)
_VOICE_TO_SID: dict[str, int] = {voice: idx for idx, (voice, _d) in enumerate(_VOICE_DEFS)}

# Required artifacts; the canonical first name is what the error message names.
_MODEL_CANDIDATES = (
    "model.onnx",
    "audio8.onnx",
    "audio8-realistic-air.onnx",
    "model.int8.onnx",
)
_TOKENS_NAME = "tokens.txt"

# Footprint estimates for the Studio Realistic pack benchmark (MiB).
MODEL_SIZE_MB = 380
RESIDENT_RAM_MB = 520


class Audio8WeightsRequiredError(RuntimeError):
    """Audio8 weights are absent; carries the model-pack coordinates for the UI."""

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
            f"Audio8 model pack '{self.pack_id}' is not installed; "
            f"missing {missing_txt}{expected}. "
            "Download the Studio Realistic pack (model.onnx, tokens.txt, optional "
            "lexicon.txt/espeak-ng-data) and place it in the Audio8 cache directory."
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
class Audio8ModelPaths:
    models_dir: Path
    model: Path
    tokens: Path
    lexicon: Path
    data_dir: Path
    dict_dir: Path
    missing: tuple[str, ...] = ()

    @property
    def is_complete(self) -> bool:
        return not self.missing


def _expand_config_path(value: Any) -> Optional[Path]:
    if not value or not isinstance(value, str):
        return None
    return Path(value).expanduser()


def get_audio8_models_dir(config: Optional[dict[str, Any]] = None) -> Path:
    """Cache dir for Audio8 weights (``<BEAM_HOME>/cache/models/audio8`` unless overridden)."""
    if isinstance(config, dict):
        for key in ("models_dir", "model_dir", "dir", "data_dir"):
            candidate = _expand_config_path(config.get(key))
            if candidate is not None:
                return candidate
    from beam_constants import get_beam_home

    return get_beam_home() / "cache" / "models" / "audio8"


def _first_existing(root: Path, names: tuple[str, ...]) -> Optional[Path]:
    for name in names:
        candidate = root / name
        if candidate.is_file():
            return candidate
    return None


def resolve_audio8_model_paths(models_dir: str | Path) -> Audio8ModelPaths:
    """Resolve the Audio8 artifacts under *models_dir*; never raises for absence."""
    root = Path(models_dir).expanduser()
    model = _first_existing(root, _MODEL_CANDIDATES)
    if model is None:
        # Packs sometimes name the ONNX after the release rather than "model".
        onnx_files = sorted(p for p in root.glob("*.onnx") if p.is_file())
        model = onnx_files[0] if onnx_files else root / _MODEL_CANDIDATES[0]
    tokens = root / _TOKENS_NAME
    missing: list[str] = []
    if not model.is_file():
        missing.append(_MODEL_CANDIDATES[0])
    if not tokens.is_file():
        missing.append(_TOKENS_NAME)
    return Audio8ModelPaths(
        models_dir=root,
        model=model,
        tokens=tokens,
        lexicon=root / "lexicon.txt",
        data_dir=root / "espeak-ng-data",
        dict_dir=root / "dict",
        missing=tuple(missing),
    )


def ensure_audio8_model_paths(models_dir: str | Path) -> Audio8ModelPaths:
    paths = resolve_audio8_model_paths(models_dir)
    if not paths.is_complete:
        raise Audio8WeightsRequiredError(
            pack_id=MODEL_PACK_ID, models_dir=str(paths.models_dir), missing=paths.missing)
    return paths


def cap_inference_threads(num_threads: Any) -> int:
    """Clamp inference threads to ``1..MAX_INFERENCE_THREADS`` (4)."""
    try:
        value = int(num_threads)
    except (TypeError, ValueError):
        value = 2
    return max(1, min(MAX_INFERENCE_THREADS, value))


def build_audio8_tts_config(
    paths: Audio8ModelPaths,
    sherpa_onnx: Any,
    *,
    num_threads: int = 2,
    noise_scale: Optional[float] = None,
    noise_scale_w: Optional[float] = None,
    length_scale: Optional[float] = None,
) -> Any:
    """Build the sherpa-onnx ``OfflineTtsConfig`` for Audio8 from resolved paths."""
    vits_kwargs: dict[str, Any] = {
        "model": str(paths.model),
        "tokens": str(paths.tokens),
        "lexicon": str(paths.lexicon) if paths.lexicon.is_file() else "",
        "data_dir": str(paths.data_dir) if paths.data_dir.is_dir() else "",
        "dict_dir": str(paths.dict_dir) if paths.dict_dir.is_dir() else "",
    }
    # Only override the vocoder knobs a user actually configured; sherpa's
    # defaults are what make the realistic pack sound natural.
    if noise_scale is not None:
        vits_kwargs["noise_scale"] = float(noise_scale)
    if noise_scale_w is not None:
        vits_kwargs["noise_scale_w"] = float(noise_scale_w)
    if length_scale is not None:
        vits_kwargs["length_scale"] = float(length_scale)
    vits_cfg = sherpa_onnx.OfflineTtsVitsModelConfig(**vits_kwargs)
    model_cfg = sherpa_onnx.OfflineTtsModelConfig(
        vits=vits_cfg,
        num_threads=cap_inference_threads(num_threads),
        provider="cpu",
        debug=False,
    )
    return sherpa_onnx.OfflineTtsConfig(model=model_cfg)


# --- Sample conversion (mock-friendly shapes) -------------------------------


def extract_audio_samples(generated: Any) -> tuple[list[float], int]:
    """``(samples, sample_rate)`` from sherpa's ``GeneratedAudio`` (or a stand-in)."""
    if generated is None:
        raise RuntimeError("Audio8 synthesis returned no audio")
    samples = getattr(generated, "samples", None)
    if samples is None:
        samples = getattr(generated, "audio", None)
    if samples is None and isinstance(generated, (tuple, list)) and len(generated) >= 1:
        samples = generated[0]
    if samples is None:
        raise RuntimeError("Audio8 synthesis returned no audio samples")
    sample_rate = getattr(generated, "sample_rate", None)
    if sample_rate is None and isinstance(generated, (tuple, list)) and len(generated) >= 2:
        sample_rate = generated[1]
    try:
        rate = int(sample_rate) if sample_rate else AUDIO8_SAMPLE_RATE
    except (TypeError, ValueError):
        rate = AUDIO8_SAMPLE_RATE
    try:
        values = [float(v) for v in list(samples)]
    except TypeError:
        values = [float(samples)]
    return values, rate


def float_samples_to_pcm16_bytes(samples: list[float]) -> bytes:
    """Float [-1, 1] samples -> little-endian signed 16-bit PCM bytes."""
    clipped = [max(-1.0, min(1.0, float(v))) for v in samples]
    return struct.pack(f"<{len(clipped)}h", *[int(v * 32767) for v in clipped])


def write_wav_file(samples: list[float], sample_rate: int, output_path: str | Path) -> str:
    """Write mono 16-bit PCM WAV; returns the written path as str."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(int(sample_rate))
        wav.writeframes(float_samples_to_pcm16_bytes(samples))
    return str(path)


def _convert_wav_to_output(wav_path: str, output_path: str) -> str:
    """Move a WAV sidecar to the requested container (ffmpeg when present)."""
    if wav_path == output_path:
        return output_path
    import shutil
    import subprocess

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        Path(wav_path).replace(output_path)
        return output_path
    result = subprocess.run(
        [ffmpeg, "-i", wav_path, "-y", "-loglevel", "error", output_path],
        capture_output=True, check=False, timeout=60, stdin=subprocess.DEVNULL)
    if result.returncode != 0:
        stderr = (result.stderr or b"").decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Audio8 audio conversion failed: {stderr}")
    Path(wav_path).unlink(missing_ok=True)
    return output_path


def _import_sherpa_onnx() -> Any:
    try:
        import sherpa_onnx

        return sherpa_onnx
    except ImportError as exc:  # pragma: no cover - exercised only without the wheel
        raise RuntimeError(
            "sherpa-onnx is not installed; install the wake-sherpa extra "
            "(sherpa-onnx==1.13.8) to enable the offline Studio Realistic pack"
        ) from exc


# Streaming latency budget: first PCM chunk after sentence punctuation must
# land under 250 ms. The engine synthesizes whole segments at once, so stream
# slices long sentences into ~80-char segments and yields each as soon as it
# is synthesized instead of waiting out the full sentence.
from agent.tts_kokoro_sherpa import STREAM_SEGMENT_MAX_CHARS, _stream_segments


class Audio8RealisticTTSProvider(TTSProvider):
    """Audio8 "Realistic Air" via sherpa-onnx; PCM streaming at 24kHz."""

    streams_pcm = True
    stream_sample_rate = AUDIO8_SAMPLE_RATE

    def __init__(
        self,
        config: Optional[dict[str, Any]] = None,
        models_dir: Optional[str | Path] = None,
    ) -> None:
        self._config: dict[str, Any] = dict(config) if isinstance(config, dict) else {}
        self._models_dir_override: Optional[Path] = (
            Path(models_dir).expanduser() if models_dir else None)
        self._engine: Any = None
        self._engine_key: Optional[str] = None
        self._engine_lock = threading.RLock()
        self._generate_lock = threading.Lock()

    # -- identity ---------------------------------------------------------
    @property
    def name(self) -> str:
        return "audio8"

    @property
    def display_name(self) -> str:
        return "Audio8 Studio Realistic (sherpa-onnx, offline)"

    @property
    def voice_compatible(self) -> bool:
        return True

    # -- config helpers ---------------------------------------------------
    def _audio8_section(self) -> dict[str, Any]:
        cfg = self._config
        for key in ("audio8", "studio-realistic", "studio_realistic"):
            section = cfg.get(key) if isinstance(cfg, dict) else None
            if isinstance(section, dict):
                return section
        return cfg if isinstance(cfg, dict) else {}

    def _models_dir(self) -> Path:
        if self._models_dir_override is not None:
            return self._models_dir_override
        return get_audio8_models_dir(self._audio8_section() or self._config or None)

    def _num_threads(self) -> int:
        return cap_inference_threads(self._audio8_section().get("num_threads", 2))

    def _voice_to_sid(self, voice: Optional[str]) -> int:
        key = (voice or DEFAULT_AUDIO8_VOICE).strip().lower()
        if key.isdigit():
            return int(key)
        overrides: dict[str, Any] = {}
        raw = self._audio8_section().get("voice_sids")
        if isinstance(raw, dict):
            overrides = raw
        if key in overrides:
            try:
                return int(overrides[key])
            except (TypeError, ValueError):
                pass
        if key in _VOICE_TO_SID:
            return _VOICE_TO_SID[key]
        # Single-speaker pack: a generic caller voice ("alloy") must not fail
        # synthesis; the model simply has one speaker.
        logger.debug("Unknown Audio8 voice %r; using speaker 0", voice)
        return 0

    # -- engine lifecycle -------------------------------------------------
    def _get_engine(self) -> Any:
        paths = ensure_audio8_model_paths(self._models_dir())
        sherpa = _import_sherpa_onnx()
        section = self._audio8_section()
        num_threads = self._num_threads()
        key = f"{paths.models_dir}::{num_threads}"
        with self._engine_lock:
            if self._engine is not None and self._engine_key == key:
                return self._engine
            config = build_audio8_tts_config(
                paths,
                sherpa,
                num_threads=num_threads,
                noise_scale=section.get("noise_scale"),
                noise_scale_w=section.get("noise_scale_w"),
                length_scale=section.get("length_scale"),
            )
            engine = sherpa.OfflineTts(config)
            self._engine = engine
            self._engine_key = key
            return engine

    def warm(self) -> None:
        """Pre-load the OfflineTts session so the first reply is hot (best-effort)."""
        try:
            self._get_engine()
            logger.info("Audio8 TTS warmed (pack %s)", MODEL_PACK_ID)
        except Exception as exc:
            logger.debug("Audio8 TTS warm-up skipped: %s", exc)

    def release(self) -> None:
        """Drop the resident OfflineTts session to bound RAM."""
        with self._engine_lock:
            self._engine = None
            self._engine_key = None
        gc.collect()

    def is_available(self) -> bool:
        """True when sherpa-onnx is importable and weights are complete."""
        try:
            _import_sherpa_onnx()
            return resolve_audio8_model_paths(self._models_dir()).is_complete
        except Exception:
            return False

    # -- catalog ----------------------------------------------------------
    def list_voices(self) -> list[dict[str, Any]]:
        return [
            {"id": voice_id, "display": display, "language": "en", "sid": idx}
            for idx, (voice_id, display) in enumerate(_VOICE_DEFS)
        ]

    def default_voice(self) -> Optional[str]:
        return DEFAULT_AUDIO8_VOICE

    def list_models(self) -> list[dict[str, Any]]:
        return [{"id": MODEL_PACK_ID, "display": "Audio8 Studio Realistic Air"}]

    def default_model(self) -> Optional[str]:
        return MODEL_PACK_ID

    def get_setup_schema(self) -> dict[str, Any]:
        return {
            "name": self.display_name,
            "badge": "Offline",
            "tag": "Audio8 Realistic Air · 24kHz · ≤4 threads · no API key",
            "env_vars": [],
        }

    # -- synthesis --------------------------------------------------------
    def _generate_float_samples(
        self, text: str, *, voice: Optional[str] = None, speed: Optional[float] = None
    ) -> tuple[list[float], int]:
        speed_val = 1.0
        if speed is not None:
            try:
                speed_val = float(speed)
            except (TypeError, ValueError):
                speed_val = 1.0
            if speed_val <= 0:
                speed_val = 1.0
            speed_val = max(0.25, min(4.0, speed_val))
        sid = self._voice_to_sid(voice)
        engine = self._get_engine()
        # OfflineTts.generate is not safe for concurrent use; serialize emission.
        with self._generate_lock:
            generated = engine.generate(text, sid=sid, speed=speed_val)
        samples, rate = extract_audio_samples(generated)
        if not samples:
            raise RuntimeError("Audio8 synthesis produced no audio")
        return samples, rate

    def synthesize(
        self, text: str, output_path: str, voice: Optional[str] = None,
        model: Optional[str] = None, speed: Optional[float] = None,
        format: str = DEFAULT_OUTPUT_FORMAT, **extra: Any,
    ) -> str:
        """Synthesize ``text`` to ``output_path`` (WAV native; ffmpeg if available)."""
        samples, rate = self._generate_float_samples(text, voice=voice, speed=speed)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        if output_path.lower().endswith(".wav"):
            return write_wav_file(samples, rate, output_path)
        # Audio8 is WAV-native: write the sidecar, then encode to the container.
        wav_path = output_path.rsplit(".", 1)[0] + ".wav" if "." in output_path else output_path + ".wav"
        write_wav_file(samples, rate, wav_path)
        return _convert_wav_to_output(wav_path, output_path)

    def stream(
        self, text: str, voice: Optional[str] = None, model: Optional[str] = None,
        format: str = "pcm", speed: Optional[float] = None, **extra: Any,
    ) -> Iterator[bytes]:
        """Yield raw int16 LE mono PCM at 24kHz (``format="pcm"``); ``"wav"`` wraps once."""
        if (format or "pcm").lower().strip() not in ("pcm", "wav"):
            raise ValueError('Audio8 stream only supports format="pcm" (default) or "wav"')
        want_wav = (format or "pcm").lower().strip() == "wav"
        if want_wav:
            samples, rate = self._generate_float_samples(text, voice=voice, speed=speed)
            pcm_bytes = float_samples_to_pcm16_bytes(samples)
            import io

            buf = io.BytesIO()
            with wave.open(buf, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(rate)
                wav.writeframes(pcm_bytes)
            yield buf.getvalue()
            return
        # Segment-by-segment: first chunk lands within the 250 ms punctuation
        # budget instead of waiting out a whole long sentence.
        for segment in _stream_segments(text):
            samples, rate = self._generate_float_samples(segment, voice=voice, speed=speed)
            pcm_bytes = float_samples_to_pcm16_bytes(samples)
            _CHUNK = 8192
            for i in range(0, len(pcm_bytes), _CHUNK):
                yield pcm_bytes[i:i + _CHUNK]
