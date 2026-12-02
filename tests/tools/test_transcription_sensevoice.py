"""Tests for SenseVoiceSmall STT (emotional & event-aware) and Sherpa VAD.

Covers transcription parsing / emotion extraction, language normalization,
model-path resolution and build config (fake sherpa), VAD configuration and
streaming callbacks (fake detector), and local-engine switching
(sensevoice vs whisper) through ``_transcribe_local``.
"""

import struct
import sys
import types
import wave
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from tools.transcription_common import STT_MODEL_CATALOG
from tools.transcription_sensevoice import (
    MODEL_PACK_ID,
    SenseVoiceRecognizer,
    SenseVoiceWeightsRequiredError,
    build_sensevoice_recognizer,
    ensure_sensevoice_model_paths,
    get_sensevoice_models_dir,
    normalize_sensevoice_language,
    parse_sensevoice_text,
    resolve_sensevoice_model_paths,
)
from tools.vad_sherpa import (
    VAD_SAMPLE_RATE,
    VAD_THRESHOLD,
    VAD_WINDOW_SIZE,
    SherpaVAD,
    build_vad_config,
    pcm_bytes_to_float32,
    resolve_vad_model_path,
)


# ---------------------------------------------------------------------------
# Fixtures / fakes
# ---------------------------------------------------------------------------


def _make_weights(root: Path) -> Path:
    models = root / "cache" / "models" / "sensevoice"
    models.mkdir(parents=True, exist_ok=True)
    (models / "model.int8.onnx").write_bytes(b"fake-onnx")
    (models / "tokens.txt").write_text("tok 0", encoding="utf-8")
    return models


def _write_wav(path: Path, samples: list[float], rate: int = 16000) -> None:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(struct.pack(f"<{len(samples)}h", *[int(v * 32767) for v in samples]))


class _FakeStream:
    def __init__(self, text: str = ""):
        self.accepted: tuple | None = None
        self.result = types.SimpleNamespace(text=text)

    def accept_waveform(self, rate: int, samples) -> None:
        self.accepted = (rate, list(samples))


class _FakeRecognizer:
    """Stand-in for sherpa_onnx OfflineRecognizer (SenseVoice)."""

    instances: list["_FakeRecognizer"] = []

    def __init__(self, config):
        self.config = config
        self.calls: list[str] = []
        type(self).instances.append(self)

    def create_stream(self, *args, **kwargs):
        return _FakeStream(self.decoded_text if hasattr(self, "decoded_text") else "<|en|><|NEUTRAL|><|Speech|>hello")

    def decode_stream(self, stream: _FakeStream) -> None:
        self.calls.append("decode")
        # Ensure result.text reflects the canned decode output.
        if hasattr(self, "decoded_text"):
            stream.result.text = self.decoded_text


@pytest.fixture()
def fake_sherpa(monkeypatch):
    """Inject a fake sherpa_onnx module (real wheel/weights never required)."""
    _FakeRecognizer.instances = []

    calls: dict[str, list] = {"sense": [], "model": [], "feat": [], "rec_cfg": []}

    class _SenseCfg:
        def __init__(self, **kw):
            calls["sense"].append(kw)
            self.kw = kw
            for k, v in kw.items():
                setattr(self, k, v)

    class _ModelCfg:
        def __init__(self, **kw):
            calls["model"].append(kw)
            self.kw = kw
            for k, v in kw.items():
                setattr(self, k, v)

    class _FeatCfg:
        def __init__(self, **kw):
            calls["feat"].append(kw)
            self.kw = kw
            for k, v in kw.items():
                setattr(self, k, v)

    class _RecCfg:
        def __init__(self, **kw):
            calls["rec_cfg"].append(kw)
            self.kw = kw
            for k, v in kw.items():
                setattr(self, k, v)

    class _OfflineRecognizer:
        def __init__(self, config):
            self.config = config

    mod = types.ModuleType("sherpa_onnx")
    mod.OfflineSenseVoiceModelConfig = _SenseCfg  # type: ignore[attr-defined]
    mod.OfflineModelConfig = _ModelCfg  # type: ignore[attr-defined]
    mod.FeatureExtractorConfig = _FeatCfg  # type: ignore[attr-defined]
    mod.OfflineRecognizerConfig = _RecCfg  # type: ignore[attr-defined]
    mod.OfflineRecognizer = _OfflineRecognizer  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sherpa_onnx", mod)
    return mod, calls


@pytest.fixture()
def beam_home(tmp_path, monkeypatch):
    home = tmp_path / "beamhome"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    try:
        from beam_constants import set_beam_home_override

        token = set_beam_home_override(None)
        yield home
        from beam_constants import reset_beam_home_override

        reset_beam_home_override(token)
    except Exception:
        yield home


@pytest.fixture(autouse=True)
def _clear_sensevoice_cache():
    from tools import transcription_sensevoice as sv

    with sv._cache_lock:
        sv._recognizer_cache.clear()
    yield
    with sv._cache_lock:
        sv._recognizer_cache.clear()


# ---------------------------------------------------------------------------
# Parsing / emotion extraction
# ---------------------------------------------------------------------------


class TestParseSenseVoiceText:
    def test_basic_happy(self):
        parsed = parse_sensevoice_text("<|en|><|HAPPY|><|Speech|>Great news today")
        assert parsed == {
            "text": "Great news today",
            "emotion": "happy",
            "events": [],
            "language": "en",
        }

    def test_sad_and_applause(self):
        parsed = parse_sensevoice_text("<|zh|><|SAD|><|APPLAUSE|>谢谢大家")
        assert parsed["emotion"] == "sad"
        assert parsed["events"] == ["applause"]
        assert parsed["language"] == "zh"
        assert parsed["text"] == "谢谢大家"

    def test_angry_and_laughter(self):
        parsed = parse_sensevoice_text("<|en|><|ANGRY|><|LAUGHTER|>This is awful")
        assert parsed["emotion"] == "angry"
        assert parsed["events"] == ["laughter"]

    def test_neutral_default_without_tags(self):
        parsed = parse_sensevoice_text("Just plain text")
        assert parsed["text"] == "Just plain text"
        assert parsed["emotion"] == "neutral"
        assert parsed["events"] == []
        assert parsed["language"] == "auto"

    def test_no_text_empty(self):
        parsed = parse_sensevoice_text("<|en|><|NEUTRAL|>")
        assert parsed["text"] == ""
        assert parsed["emotion"] == "neutral"
        assert parsed["language"] == "en"

    def test_multiple_events_dedup_preserve_order(self):
        parsed = parse_sensevoice_text("<|en|><|HAPPY|><|LAUGHTER|><|APPLAUSE|><|LAUGHTER|>ha")
        assert parsed["events"] == ["laughter", "applause"]

    def test_case_insensitive_and_whitespace_collapse(self):
        parsed = parse_sensevoice_text("  <|En|><|happy|>  hello   world  ")
        assert parsed["text"] == "hello world"
        assert parsed["emotion"] == "happy"
        assert parsed["language"] == "en"

    def test_unknown_tokens_removed_from_text(self):
        parsed = parse_sensevoice_text("<|en|><|NEUTRAL|><|BGM|><|Speech|>hi")
        assert parsed["text"] == "hi"
        assert parsed["events"] == []


# ---------------------------------------------------------------------------
# Language normalization / model paths / build config
# ---------------------------------------------------------------------------


class TestModelPathResolution:
    def test_models_dir_defaults_to_beam_home_cache(self, beam_home):
        assert get_sensevoice_models_dir() == beam_home / "cache" / "models" / "sensevoice"

    def test_models_dir_override_from_config(self, tmp_path):
        cfg = {"models_dir": str(tmp_path / "custom")}
        assert get_sensevoice_models_dir(cfg) == tmp_path / "custom"

    def test_resolve_complete_weights(self, beam_home):
        models = _make_weights(beam_home)
        paths = resolve_sensevoice_model_paths(models)
        assert paths.is_complete
        assert paths.missing == ()
        assert paths.model == models / "model.int8.onnx"
        assert ensure_sensevoice_model_paths(models).is_complete

    def test_resolve_missing_reports_missing_names(self, beam_home):
        paths = resolve_sensevoice_model_paths(beam_home / "cache" / "models" / "sensevoice")
        assert not paths.is_complete
        assert "model.int8.onnx" in paths.missing
        assert "tokens.txt" in paths.missing

    def test_ensure_raises_structured_error(self, beam_home):
        with pytest.raises(SenseVoiceWeightsRequiredError) as exc_info:
            ensure_sensevoice_model_paths(beam_home / "cache" / "models" / "sensevoice")
        err = exc_info.value
        assert err.pack_id == "sensevoice-small-int8"
        assert MODEL_PACK_ID == "sensevoice-small-int8"
        assert "sensevoice-small-int8" in str(err)
        assert "model.int8.onnx" in str(err)
        assert err.to_dict()["pack_id"] == "sensevoice-small-int8"

    def test_fallback_to_model_onnx(self, beam_home):
        models = beam_home / "cache" / "models" / "sensevoice"
        models.mkdir(parents=True)
        (models / "model.onnx").write_bytes(b"x")
        (models / "tokens.txt").write_text("t", encoding="utf-8")
        paths = resolve_sensevoice_model_paths(models)
        assert paths.is_complete
        assert paths.model == models / "model.onnx"


class TestLanguageNormalization:
    @pytest.mark.parametrize(
        ("hint", "expected"),
        [("en", "en"), ("EN-us", "en"), ("zh", "zh"), ("ja", "ja"), ("ko", "ko"),
         ("yue", "yue"), (None, "auto"), ("", "auto"), ("fr", "auto")],
    )
    def test_normalize(self, hint, expected):
        assert normalize_sensevoice_language(hint) == expected


class TestBuildRecognizerConfig:
    def test_build_uses_sensevoice_classes(self, beam_home, fake_sherpa):
        mod, calls = fake_sherpa
        models = _make_weights(beam_home)
        paths = resolve_sensevoice_model_paths(models)
        recognizer = build_sensevoice_recognizer(paths, mod, language="en")
        assert recognizer is not None
        assert calls["sense"], calls
        kw = calls["sense"][0]
        assert kw["model"] == str(models / "model.int8.onnx")
        assert kw["language"] == "en"
        assert kw["use_itn"] is False
        assert calls["model"][0]["tokens"] == str(models / "tokens.txt")
        assert calls["feat"][0]["sampling_rate"] == 16000
        assert calls["feat"][0]["feature_dim"] == 80


# ---------------------------------------------------------------------------
# Recognizer transcribe (mocked sherpa + real WAV file)
# ---------------------------------------------------------------------------


class TestSenseVoiceTranscribe:
    def test_transcribe_returns_clean_dict(self, beam_home, monkeypatch, tmp_path):
        _make_weights(beam_home)
        recognizer_mod = MagicMock()
        fake = _FakeRecognizer(MagicMock())
        fake.decoded_text = "<|en|><|HAPPY|><|Speech|>Hello from sensevoice"
        recognizer_mod.OfflineRecognizer.return_value = fake

        # Patch the lazy import + config builders so no real sherpa/weights load.
        import tools.transcription_sensevoice as sv

        monkeypatch.setattr(sv, "_import_sherpa_onnx", lambda: recognizer_mod)
        monkeypatch.setattr(sv, "build_sensevoice_recognizer", lambda *a, **k: fake)
        wav_path = tmp_path / "in.wav"
        _write_wav(wav_path, [0.1] * 1600)
        svc = SenseVoiceRecognizer(models_dir=str(beam_home / "cache" / "models" / "sensevoice"))
        parsed = svc.transcribe(str(wav_path))
        assert parsed["text"] == "Hello from sensevoice"
        assert parsed["emotion"] == "happy"
        assert parsed["events"] == []
        assert parsed["language"] == "en"

    def test_release_clears_recognizer(self, beam_home, monkeypatch, tmp_path):
        _make_weights(beam_home)
        import tools.transcription_sensevoice as sv

        fake = _FakeRecognizer(MagicMock())
        monkeypatch.setattr(sv, "_import_sherpa_onnx", lambda: MagicMock())
        monkeypatch.setattr(sv, "build_sensevoice_recognizer", lambda *a, **k: fake)
        svc = SenseVoiceRecognizer(models_dir=str(beam_home / "cache" / "models" / "sensevoice"))
        wav_path = tmp_path / "in.wav"
        _write_wav(wav_path, [0.1] * 1600)
        svc.transcribe(str(wav_path))
        assert svc._recognizer is not None
        svc.release()
        assert svc._recognizer is None

    def test_missing_weights_raises_structured(self, beam_home, monkeypatch, tmp_path):
        import tools.transcription_sensevoice as sv

        monkeypatch.setattr(sv, "_import_sherpa_onnx", lambda: MagicMock())
        wav_path = tmp_path / "in.wav"
        _write_wav(wav_path, [0.0] * 160)
        svc = SenseVoiceRecognizer(models_dir=str(tmp_path / "empty"))
        with pytest.raises(SenseVoiceWeightsRequiredError) as exc_info:
            svc.transcribe(str(wav_path))
        assert exc_info.value.pack_id == "sensevoice-small-int8"


# ---------------------------------------------------------------------------
# VAD
# ---------------------------------------------------------------------------


class _FakeVADDetector:
    def __init__(self, vad_config, buffer_size: float = 60.0):
        self.vad_config = vad_config
        self.buffer_size = buffer_size
        self.speaking = False
        self.fed: list[list[float]] = []

    def accept_waveform(self, samples) -> None:
        self.fed.append(list(samples))
        # Silence (near-zero energy) = not speaking; anything else = speech.
        self.speaking = any(abs(v) > 0.05 for v in samples)

    def is_speech_detected(self) -> bool:
        return self.speaking

    def flush(self) -> None:
        pass

    def reset(self) -> None:
        self.speaking = False

    def empty(self) -> bool:
        return True


@pytest.fixture()
def fake_vad_sherpa(monkeypatch):
    mod = types.ModuleType("sherpa_onnx")
    calls: dict[str, list] = {"silero": [], "vad": []}

    class _Silero:
        def __init__(self, **kw):
            calls["silero"].append(kw)
            self.kw = kw
            for k, v in kw.items():
                setattr(self, k, v)

    class _VadCfg:
        def __init__(self, **kw):
            calls["vad"].append(kw)
            self.kw = kw
            for k, v in kw.items():
                setattr(self, k, v)

    mod.SileroVadModelConfig = _Silero  # type: ignore[attr-defined]
    mod.VadModelConfig = _VadCfg  # type: ignore[attr-defined]
    mod.VoiceActivityDetector = _FakeVADDetector  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sherpa_onnx", mod)
    return mod, calls


class TestSherpaVAD:
    def test_config_defaults(self, fake_vad_sherpa, tmp_path):
        mod, calls = fake_vad_sherpa
        model = tmp_path / "silero_vad.onnx"
        model.write_bytes(b"x")
        build_vad_config(mod, model, sample_rate=16000, window_size=512, threshold=0.5)
        assert calls["silero"][0]["window_size"] == 512
        assert calls["silero"][0]["threshold"] == 0.5
        assert calls["vad"][0]["sample_rate"] == 16000

    def test_resolve_model_path(self, tmp_path):
        model = tmp_path / "silero_vad.onnx"
        model.write_bytes(b"x")
        assert resolve_vad_model_path(str(model)) == model
        with pytest.raises(FileNotFoundError, match="Silero VAD"):
            resolve_vad_model_path(str(tmp_path / "missing.onnx"))

    def test_feed_pcm_fires_start_and_end(self, fake_vad_sherpa, tmp_path, monkeypatch):
        import tools.vad_sherpa as vad_mod

        model = tmp_path / "silero_vad.onnx"
        model.write_bytes(b"x")
        monkeypatch.setattr(vad_mod, "_import_sherpa_onnx", lambda: sys.modules["sherpa_onnx"])
        events: list[str] = []
        vad = SherpaVAD(
            str(model),
            on_speech_start=lambda: events.append("start"),
            on_speech_end=lambda: events.append("end"),
        )
        speech_pcm = struct.pack("<800h", *[10000] * 800)
        silence_pcm = struct.pack("<800h", *[0] * 800)
        assert vad.feed_pcm(speech_pcm) is True
        assert events == ["start"]
        assert vad.feed_pcm(silence_pcm) is False
        assert events == ["start", "end"]
        # Constant 16kHz / window / threshold contract.
        assert vad.sample_rate == 16000
        assert vad.window_size == 512
        assert vad.threshold == 0.5

    def test_pcm_bytes_conversion(self):
        samples = pcm_bytes_to_float32(struct.pack("<3h", -32767, 0, 16383))
        assert samples[0] == pytest.approx(-1.0)
        assert samples[1] == 0.0
        assert samples[2] == pytest.approx(0.5, abs=0.01)

    def test_invalid_sample_rate_rejected(self, tmp_path):
        model = tmp_path / "silero_vad.onnx"
        model.write_bytes(b"x")
        with pytest.raises(ValueError, match="16000"):
            SherpaVAD(str(model), sample_rate=8000)


# ---------------------------------------------------------------------------
# Catalog + engine switching
# ---------------------------------------------------------------------------


class TestEngineSwitching:
    def test_catalog_contains_sensevoice(self):
        assert "sensevoice" in STT_MODEL_CATALOG["local"]

    def test_normalize_aliases(self):
        from tools.transcription_local import _normalize_local_model

        assert _normalize_local_model("sensevoice") == "sensevoice"
        assert _normalize_local_model("SenseVoiceSmall") == "sensevoice"

    def test_resolve_engine(self):
        from tools.transcription_local import _resolve_local_engine

        assert _resolve_local_engine("sensevoice", {}) == "sensevoice"
        assert _resolve_local_engine("base", {}) == "whisper"
        assert _resolve_local_engine("base", {"engine": "sensevoice"}) == "sensevoice"
        assert _resolve_local_engine("sensevoice", {"engine": "whisper"}) == "whisper"

    def test_transcribe_local_delegates_to_sensevoice(self, monkeypatch, tmp_path):
        from tools import transcription_tools

        wav_path = tmp_path / "in.wav"
        _write_wav(wav_path, [0.0] * 160)
        called: dict[str, str] = {}

        def _fake_sv(file_path, model_name=None, *, language=None, prompt=None):
            called["model"] = model_name or ""
            return {"success": True, "transcript": "hi", "provider": "sensevoice",
                    "emotion": "happy", "events": [], "language": "en"}

        monkeypatch.setattr(transcription_tools, "_load_stt_config", lambda: {"local": {"model": "sensevoice"}})
        monkeypatch.setattr(transcription_tools, "_transcribe_sensevoice", _fake_sv)
        result = transcription_tools._transcribe_local(str(wav_path), "sensevoice")
        assert result["success"] is True
        assert result["provider"] == "sensevoice"
        assert called["model"] == "sensevoice"

    def test_transcribe_local_whisper_unaffected(self, monkeypatch, tmp_path):
        from tools import transcription_tools

        wav_path = tmp_path / "in.wav"
        _write_wav(wav_path, [0.0] * 160)
        monkeypatch.setattr(transcription_tools, "_load_stt_config", lambda: {"local": {"model": "base"}})
        monkeypatch.setattr(
            transcription_tools, "_transcribe_sensevoice",
            lambda *a, **k: pytest.fail("whisper must not call sensevoice"))
        monkeypatch.setattr(transcription_tools, "_HAS_FASTER_WHISPER", False)
        monkeypatch.setattr(transcription_tools, "_try_lazy_install_stt", lambda: False)
        result = transcription_tools._transcribe_local(str(wav_path), "base")
        assert result["success"] is False
        assert "faster-whisper" in result["error"]
