"""Offline Kokoro v1.0 TTS via sherpa-onnx (primary local engine, Piper fallback).

Kokoro v1.0 (82M params, ~82MB ONNX + voices) synthesizes at 24kHz through
``sherpa_onnx.OfflineTts`` with ``OfflineTtsKokoroModelConfig`` and streams
raw int16 PCM for the speaker path (:attr:`TTSProvider.streams_pcm`).

Weights live in ``<BEAM_HOME>/cache/models/kokoro/``::

    kokoro-v1.0.onnx   voices.bin   tokens.txt   espeak-ng-data/

Missing weights raise :class:`ModelDownloadRequiredError` (pack ``kokoro-v1.0``)
instead of a generic failure so the tool surface can point at the downloader.
When sherpa-onnx cannot run but Piper is installed, synthesis transparently
falls back to Piper unless configured off (``tts.kokoro.fallback: none``).

Resident RAM is bounded to a single loaded :class:`OfflineTts` session
(~80--150MB total with ONNX overhead). :meth:`release` drops the session and
forces a GC pass; the ``tools.tts_tool`` lifecycle lease layer calls it when
speech goes idle.
"""

from __future__ import annotations

import gc
import logging
import struct
import threading
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

from agent.tts_provider import DEFAULT_OUTPUT_FORMAT, TTSProvider

logger = logging.getLogger("agent.tts_kokoro_sherpa")

MODEL_PACK_ID = "kokoro-v1.0"
DEFAULT_KOKORO_VOICE = "af_bella"
KOKORO_SAMPLE_RATE = 24000

# Files sherpa-onnx needs for OfflineTtsKokoroModelConfig. espeak-ng-data is a
# directory (espeak phonemizer data); the rest are files.
_REQUIRED_FILES = ("kokoro-v1.0.onnx", "voices.bin", "tokens.txt")
_REQUIRED_DIRS = ("espeak-ng-data",)
# Fallback file name when the cache holds a single ONNX with a different name.
_FALLBACK_ONNX_NAME = "kokoro-v1.0.onnx"

# Kokoro v1.0 voice catalog. Order doubles as speaker-id (sid) order for
# voices.bin: sherpa-onnx indexes speakers by position in this table. Users
# whose weights order differs may override via tts.kokoro.voice_sids (name -> id).
# Prefix encodes language + gender: a=American, b=British, j=Japanese,
# z=Chinese, e=Spanish, f=French, h=Hindi, i=Italian, p=Portuguese;
# second letter f/m = female/male.
_VOICE_DEFS: tuple[tuple[str, str], ...] = (
    ("af_bella", "Bella (American female)"),
    ("af_sarah", "Sarah (American female)"),
    ("af_nova", "Nova (American female)"),
    ("af_sky", "Sky (American female)"),
    ("af_alloy", "Alloy (American female)"),
    ("af_aoede", "Aoede (American female)"),
    ("af_zephyr", "Zephyr (American female)"),
    ("af_kore", "Kore (American female)"),
    ("af_nicole", "Nicole (American female)"),
    ("af_heart", "Heart (American female)"),
    ("am_adam", "Adam (American male)"),
    ("am_michael", "Michael (American male)"),
    ("am_echo", "Echo (American male)"),
    ("am_eric", "Eric (American male)"),
    ("am_liam", "Liam (American male)"),
    ("am_puck", "Puck (American male)"),
    ("bf_emma", "Emma (British female)"),
    ("bf_isabella", "Isabella (British female)"),
    ("bf_alice", "Alice (British female)"),
    ("bm_george", "George (British male)"),
    ("bm_lewis", "Lewis (British male)"),
    ("bm_fable", "Fable (British male)"),
    ("jf_tebukuro", "Te bukuro (Japanese female)"),
    ("jf_alpha", "Alpha (Japanese female)"),
    ("jm_kumo", "Kumo (Japanese male)"),
    ("zf_xiaobei", "Xiaobei (Chinese female)"),
    ("zf_xiaoni", "Xiaoni (Chinese female)"),
    ("zf_xiaoxiao", "Xiaoxiao (Chinese female)"),
    ("zf_xiaoyi", "Xiaoyi (Chinese female)"),
    ("zm_yunjian", "Yunjian (Chinese male)"),
    ("zm_yunxi", "Yunxi (Chinese male)"),
    ("zm_yunjia", "Yunjia (Chinese male)"),
    ("zm_yunyang", "Yunyang (Chinese male)"),
    ("ef_dora", "Dora (Spanish female)"),
    ("em_alex", "Alex (Spanish male)"),
    ("em_george", "George (Spanish male)"),
    ("ff_siwis", "Siwis (French female)"),
    ("hf_alpha", "Alpha (Hindi female)"),
    ("hf_beta", "Beta (Hindi female)"),
    ("hm_omega", "Omega (Hindi male)"),
    ("hm_psi", "Psi (Hindi male)"),
    ("if_sara", "Sara (Italian female)"),
    ("im_nicola", "Nicola (Italian male)"),
    ("im_lorenzo", "Lorenzo (Italian male)"),
    ("pf_dona", "Dona (Portuguese female)"),
    ("pm_alex", "Alex (Portuguese male)"),
    ("pm_santa", "Santa (Portuguese male)"),
)

_LANG_BY_PREFIX = {
    "a": "en-us",
    "b": "en-gb",
    "j": "ja",
    "z": "zh",
    "e": "es",
    "f": "fr",
    "h": "hi",
    "i": "it",
    "p": "pt",
}

_VOICE_DISPLAY = dict(_VOICE_DEFS)
_VOICE_TO_SID: dict[str, int] = {voice: idx for idx, (voice, _d) in enumerate(_VOICE_DEFS)}


class ModelDownloadRequiredError(RuntimeError):
    """Kokoro weights are absent; carries the model-pack coordinates for the UI.

    ``pack_id`` is the stable model-pack key (``kokoro-v1.0``), ``models_dir``
    the expected cache location, and ``missing`` the absent file/dir names.
    """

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
            f"Kokoro model pack '{self.pack_id}' is not installed; "
            f"missing {missing_txt}{expected}. "
            "Download the Kokoro v1.0 pack (kokoro-v1.0.onnx, voices.bin, tokens.txt, "
            "espeak-ng-data) and place it in the Kokoro cache directory, or install "
            "Piper for a fully offline fallback."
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
class KokoroModelPaths:
    models_dir: Path
    model: Path
    voices: Path
    tokens: Path
    data_dir: Path
    missing: tuple[str, ...] = ()

    @property
    def is_complete(self) -> bool:
        return not self.missing


def _expand_config_path(value: Any) -> Optional[Path]:
    if not value or not isinstance(value, str):
        return None
    return Path(value).expanduser()


def get_kokoro_models_dir(config: Optional[dict[str, Any]] = None) -> Path:
    """Cache dir for Kokoro weights (``<BEAM_HOME>/cache/models/kokoro`` unless overridden)."""
    if isinstance(config, dict):
        for key in ("models_dir", "model_dir", "dir", "data_dir"):
            candidate = _expand_config_path(config.get(key))
            if candidate is not None:
                return candidate
    from beam_constants import get_beam_home

    return get_beam_home() / "cache" / "models" / "kokoro"


def resolve_kokoro_model_paths(models_dir: str | Path) -> KokoroModelPaths:
    """Resolve required artifacts under *models_dir*; never raises for absence.

    ``missing`` lists whatever is absent so callers can distinguish "not yet
    downloaded" from "partially downloaded".
    """
    root = Path(models_dir).expanduser()
    model = root / _FALLBACK_ONNX_NAME
    voices = root / "voices.bin"
    tokens = root / "tokens.txt"
    data_dir = root / "espeak-ng-data"
    missing: list[str] = []
    if not model.is_file():
        missing.append(_FALLBACK_ONNX_NAME)
    if not voices.is_file():
        missing.append("voices.bin")
    if not tokens.is_file():
        missing.append("tokens.txt")
    if not data_dir.is_dir():
        missing.append("espeak-ng-data")
    return KokoroModelPaths(
        models_dir=root, model=model, voices=voices, tokens=tokens,
        data_dir=data_dir, missing=tuple(missing))


def ensure_kokoro_model_paths(models_dir: str | Path) -> KokoroModelPaths:
    paths = resolve_kokoro_model_paths(models_dir)
    if not paths.is_complete:
        raise ModelDownloadRequiredError(
            pack_id=MODEL_PACK_ID, models_dir=str(paths.models_dir), missing=paths.missing)
    return paths


def kokoro_lang_for_voice(voice: Optional[str]) -> str:
    """sherpa-onnx ``lang`` for *voice* (prefix-derived, ``en-us`` as default)."""
    key = (voice or "").strip().lower()
    if key and key[0] in _LANG_BY_PREFIX:
        return _LANG_BY_PREFIX[key[0]]
    return "en-us"


def build_kokoro_sherpa_config(
    paths: KokoroModelPaths,
    sherpa_onnx: Any,
    *,
    voice: Optional[str] = None,
    num_threads: int = 1,
    lang: Optional[str] = None,
) -> Any:
    """Build the sherpa-onnx ``OfflineTtsConfig`` for Kokoro from resolved paths."""
    kokoro_cfg = sherpa_onnx.OfflineTtsKokoroModelConfig(
        model=str(paths.model),
        voices=str(paths.voices),
        tokens=str(paths.tokens),
        data_dir=str(paths.data_dir),
        lang=lang or kokoro_lang_for_voice(voice),
    )
    model_cfg = sherpa_onnx.OfflineTtsModelConfig(
        kokoro=kokoro_cfg,
        num_threads=int(num_threads) if num_threads else 1,
        provider="cpu",
        debug=False,
    )
    return sherpa_onnx.OfflineTtsConfig(model=model_cfg)


# --- Sample conversion (take mock-friendly shapes) --------------------------


def extract_audio_samples(generated: Any) -> tuple[list[float], int]:
    """``(samples, sample_rate)`` from sherpa's ``GeneratedAudio`` (or a stand-in)."""
    if generated is None:
        raise RuntimeError("Kokoro synthesis returned no audio")
    samples = getattr(generated, "samples", None)
    if samples is None:
        samples = getattr(generated, "audio", None)
    if samples is None and isinstance(generated, (tuple, list)) and len(generated) >= 1:
        samples = generated[0]
    if samples is None:
        raise RuntimeError("Kokoro synthesis returned no audio samples")
    sample_rate = getattr(generated, "sample_rate", None)
    if sample_rate is None and isinstance(generated, (tuple, list)) and len(generated) >= 2:
        sample_rate = generated[1]
    try:
        rate = int(sample_rate) if sample_rate else KOKORO_SAMPLE_RATE
    except (TypeError, ValueError):
        rate = KOKORO_SAMPLE_RATE
    if rate != KOKORO_SAMPLE_RATE:
        logger.debug("Kokoro engine reported %d Hz; streaming at %d Hz", rate, KOKORO_SAMPLE_RATE)
    # numpy arrays (float32), lists, and other array-likes all collapse to float.
    try:
        values = [float(v) for v in list(samples)]
    except TypeError:
        values = [float(samples)]
    return values, rate


def float_samples_to_pcm16_bytes(samples: list[float]) -> bytes:
    """Float [-1, 1] samples -> little-endian signed 16-bit PCM bytes."""
    clipped = [max(-1.0, min(1.0, float(v))) for v in samples]
    return struct.pack(f"<{len(clipped)}h", *[int(v * 32767) for v in clipped])


# Streaming latency budget: first PCM chunk after sentence punctuation must
# land under 250 ms. The engine synthesizes whole segments at once, so stream
# slices long sentences into ~80-char segments and yields each as soon as it
# is synthesized instead of waiting out the full sentence.
STREAM_SEGMENT_MAX_CHARS = 80


def _stream_segments(text: str, max_chars: int = STREAM_SEGMENT_MAX_CHARS) -> list[str]:
    """Split *text* into speakable segments of at most *max_chars* chars."""
    words = text.split()

    if not words:
        return []

    segments: list[str] = []
    current = ""

    for word in words:
        if len(current) + 1 + len(word) > max_chars and current:
            segments.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()

    if current:
        segments.append(current)

    return segments


def write_wav_file(
    samples: list[float], sample_rate: int, output_path: str | Path
) -> str:
    """Write mono 16-bit PCM WAV; returns the written path as str."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = float_samples_to_pcm16_bytes(samples)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(int(sample_rate))
        wav.writeframes(pcm)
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
        raise RuntimeError(f"Kokoro audio conversion failed: {stderr}")
    Path(wav_path).unlink(missing_ok=True)
    return output_path


def _import_sherpa_onnx() -> Any:
    try:
        import sherpa_onnx

        return sherpa_onnx
    except ImportError as exc:  # pragma: no cover - exercised only without the wheel
        raise RuntimeError(
            "sherpa-onnx is not installed; install the wake-sherpa extra "
            "(sherpa-onnx==1.13.8) to enable offline Kokoro TTS"
        ) from exc


class KokoroSherpaTTSProvider(TTSProvider):
    """Kokoro v1.0 via sherpa-onnx; PCM streaming at 24kHz; Piper fallback."""

    streams_pcm = True
    stream_sample_rate = KOKORO_SAMPLE_RATE

    def __init__(
        self,
        config: Optional[dict[str, Any]] = None,
        models_dir: Optional[str | Path] = None,
    ) -> None:
        self._config: dict[str, Any] = dict(config) if isinstance(config, dict) else {}
        self._models_dir_override: Optional[Path] = (
            Path(models_dir).expanduser() if models_dir else None
        )
        self._engine: Any = None
        self._engine_key: Optional[str] = None
        self._engine_lock = threading.RLock()
        self._generate_lock = threading.Lock()

    # -- identity ---------------------------------------------------------
    @property
    def name(self) -> str:
        return "kokoro"

    @property
    def display_name(self) -> str:
        return "Kokoro v1.0 (sherpa-onnx, offline)"

    @property
    def voice_compatible(self) -> bool:
        return True

    # -- config helpers ---------------------------------------------------
    def _kokoro_section(self) -> dict[str, Any]:
        cfg = self._config
        section = cfg.get("kokoro") if isinstance(cfg, dict) else None
        return section if isinstance(section, dict) else cfg if isinstance(cfg, dict) else {}

    def _models_dir(self) -> Path:
        if self._models_dir_override is not None:
            return self._models_dir_override
        return get_kokoro_models_dir(self._kokoro_section() or self._config or None)

    def _fallback_enabled(self) -> bool:
        raw = self._kokoro_section().get("fallback", "piper")
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() not in ("none", "off", "false", "no", "")

    def _voice_to_sid(self, voice: Optional[str]) -> int:
        key = (voice or DEFAULT_KOKORO_VOICE).strip().lower()
        if key.isdigit():
            return int(key)
        overrides: dict[str, Any] = {}
        raw = self._kokoro_section().get("voice_sids")
        if isinstance(raw, dict):
            overrides = raw
        if key in overrides:
            try:
                return int(overrides[key])
            except (TypeError, ValueError):
                pass
        if key in _VOICE_TO_SID:
            return _VOICE_TO_SID[key]
        raise ValueError(
            f"Unknown Kokoro voice {voice!r}; choose one of: "
            + ", ".join(v for v, _d in _VOICE_DEFS)
        )

    # -- engine lifecycle -------------------------------------------------
    def _get_engine(self, *, voice: Optional[str] = None, num_threads: int = 1) -> Any:
        paths = ensure_kokoro_model_paths(self._models_dir())
        sherpa = _import_sherpa_onnx()
        key = f"{paths.models_dir}::{kokoro_lang_for_voice(voice)}::{num_threads}"
        with self._engine_lock:
            if self._engine is not None and self._engine_key == key:
                return self._engine
            config = build_kokoro_sherpa_config(
                paths, sherpa, voice=voice, num_threads=num_threads)
            engine = sherpa.OfflineTts(config)
            self._engine = engine
            self._engine_key = key
            return engine

    def warm(self) -> None:
        """Pre-load the OfflineTts session so the first reply is hot (best-effort)."""
        try:
            self._get_engine()
            logger.info("Kokoro TTS warmed (pack %s)", MODEL_PACK_ID)
        except Exception as exc:
            logger.debug("Kokoro TTS warm-up skipped: %s", exc)

    def release(self) -> None:
        """Drop the resident OfflineTts session to bound RAM (~80--150MB with weights)."""
        with self._engine_lock:
            self._engine = None
            self._engine_key = None
        gc.collect()

    def is_available(self) -> bool:
        """True when sherpa-onnx is importable and weights are complete."""
        try:
            _import_sherpa_onnx()
            return resolve_kokoro_model_paths(self._models_dir()).is_complete
        except Exception:
            return False

    # -- catalog ----------------------------------------------------------
    def list_voices(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx, (voice_id, display) in enumerate(_VOICE_DEFS):
            lang = kokoro_lang_for_voice(voice_id)
            gender = "female" if len(voice_id) > 1 and voice_id[1] == "f" else "male"
            out.append({
                "id": voice_id,
                "display": display,
                "language": lang,
                "gender": gender,
                # sid mirrors voices.bin ordering; user-overridable via config.
                "sid": idx,
            })
        return out

    def default_voice(self) -> Optional[str]:
        return DEFAULT_KOKORO_VOICE

    def list_models(self) -> list[dict[str, Any]]:
        return [{"id": MODEL_PACK_ID, "display": "Kokoro v1.0 (82M)"}]

    def default_model(self) -> Optional[str]:
        return MODEL_PACK_ID

    def get_setup_schema(self) -> dict[str, Any]:
        return {
            "name": self.display_name,
            "badge": "Offline",
            "tag": "Kokoro v1.0 · 82M · 24kHz · no API key",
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
        engine = self._get_engine(voice=voice)
        # OfflineTts.generate is not safe for concurrent use; serialize emission.
        # The engine itself stays singleton so RAM stays bounded.
        with self._generate_lock:
            generated = engine.generate(text, sid=sid, speed=speed_val)
        samples, rate = extract_audio_samples(generated)
        if not samples:
            raise RuntimeError("Kokoro synthesis produced no audio")
        return samples, rate

    @staticmethod
    def _is_piper_available() -> bool:
        import importlib.util

        return importlib.util.find_spec("piper") is not None

    def _synthesize_with_piper(
        self, text: str, output_path: str, *, voice: Optional[str] = None,
        speed: Optional[float] = None, fmt: str = DEFAULT_OUTPUT_FORMAT,
    ) -> str:
        """Piper fallback path (returns the written path)."""
        from tools.tts_tool_local import _generate_piper_tts

        piper_cfg: dict[str, Any] = {}
        raw_piper = self._config.get("piper") if isinstance(self._config, dict) else None
        if isinstance(raw_piper, dict):
            piper_cfg = dict(raw_piper)
        if voice and isinstance(voice, str) and voice not in _VOICE_TO_SID:
            # A Piper voice name needs a sidecar of its own; only pass through
            # non-Kokoro voices so a Kokoro voice can never be mistaken for one.
            piper_cfg.setdefault("voice", voice)
        wav_path = output_path if output_path.lower().endswith(".wav") else output_path.rsplit(".", 1)[0] + ".wav"
        Path(wav_path).parent.mkdir(parents=True, exist_ok=True)
        written = _generate_piper_tts(text, wav_path, {"piper": piper_cfg})
        return _convert_wav_to_output(written, output_path) if written != output_path else written

    def _fallback_or_raise(
        self, exc: Exception, text: str, output_path: str, *, voice: Optional[str],
        speed: Optional[float], fmt: str,
    ) -> str:
        if not self._fallback_enabled() or not self._is_piper_available():
            raise exc  # type: ignore[misc]
        logger.info("Kokoro unavailable (%s); falling back to Piper", exc)
        return self._synthesize_with_piper(
            text, output_path, voice=voice, speed=speed, fmt=fmt)

    def synthesize(
        self, text: str, output_path: str, voice: Optional[str] = None,
        model: Optional[str] = None, speed: Optional[float] = None,
        format: str = DEFAULT_OUTPUT_FORMAT, **extra: Any,
    ) -> str:
        """Synthesize ``text`` to ``output_path`` (WAV native; ffmpeg if available)."""
        fmt = (format or DEFAULT_OUTPUT_FORMAT).lower().strip().lstrip(".")
        if fmt not in ("wav", "mp3", "ogg", "opus", "flac"):
            fmt = "wav"
        try:
            samples, rate = self._generate_float_samples(text, voice=voice, speed=speed)
        except ModelDownloadRequiredError as exc:
            return self._fallback_or_raise(
                exc, text, output_path, voice=voice, speed=speed, fmt=fmt)
        except RuntimeError as exc:
            # sherpa missing (RuntimeError from _import_sherpa_onnx) also falls back.
            if "sherpa-onnx is not installed" in str(exc):
                return self._fallback_or_raise(
                    exc, text, output_path, voice=voice, speed=speed, fmt=fmt)
            raise
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        if output_path.lower().endswith(".wav"):
            return write_wav_file(samples, rate, output_path)
        # Kokoro is WAV-native: write the sidecar, then encode to the container.
        wav_path = output_path.rsplit(".", 1)[0] + ".wav" if "." in output_path else output_path + ".wav"
        write_wav_file(samples, rate, wav_path)
        return _convert_wav_to_output(wav_path, output_path)

    def stream(
        self, text: str, voice: Optional[str] = None, model: Optional[str] = None,
        format: str = "pcm", speed: Optional[float] = None, **extra: Any,
    ) -> Iterator[bytes]:
        """Yield raw int16 LE mono PCM at 24kHz (``format="pcm"``); ``"wav"`` wraps once.

        PCM streams segment-by-segment so the first chunk lands within the
        250 ms punctuation budget (a whole long sentence would blow it);
        ``"wav"`` keeps the single-shot wrap for file consumers.
        """
        if (format or "pcm").lower().strip() not in ("pcm", "wav"):
            raise ValueError('Kokoro stream only supports format="pcm" (default) or "wav"')
        want_wav = (format or "pcm").lower().strip() == "wav"
        if want_wav:
            samples, rate = self._kokoro_samples_or_piper(text, voice=voice, speed=speed)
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
        for segment in _stream_segments(text):
            samples, rate = self._kokoro_samples_or_piper(segment, voice=voice, speed=speed)
            pcm_bytes = float_samples_to_pcm16_bytes(samples)
            # 8KB chunks keep the speaker prefetcher responsive without spamming events.
            _CHUNK = 8192
            for i in range(0, len(pcm_bytes), _CHUNK):
                yield pcm_bytes[i:i + _CHUNK]

    def _kokoro_samples_or_piper(
        self, text: str, *, voice: Optional[str] = None, speed: Optional[float] = None
    ) -> tuple[list[float], int]:
        """Synthesize *text*; falls back to Piper when Kokoro weights are absent."""
        try:
            return self._generate_float_samples(text, voice=voice, speed=speed)
        except ModelDownloadRequiredError as exc:
            if not self._fallback_enabled() or not self._is_piper_available():
                raise
            logger.info("Kokoro unavailable (%s); Piper fallback stream", exc)
            return self._piper_pcm_samples(text, voice=voice, speed=speed), KOKORO_SAMPLE_RATE

    def _piper_pcm_samples(
        self, text: str, *, voice: Optional[str] = None, speed: Optional[float] = None,
    ) -> list[float]:
        import tempfile

        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        try:
            self._synthesize_with_piper(text, tmp.name, voice=voice, speed=speed, fmt="wav")
            with wave.open(tmp.name, "rb") as wav:
                rate = wav.getframerate()
                raw = wav.readframes(wav.getnframes())
                vals: list[float] = []
                for i in range(0, len(raw) - 1, 2):
                    vals.append(struct.unpack_from("<h", raw, i)[0] / 32767.0)
                if rate != KOKORO_SAMPLE_RATE:
                    logger.debug("Piper fallback rate %d Hz; resampling not applied", rate)
                return vals
        finally:
            Path(tmp.name).unlink(missing_ok=True)
