"""Tests for the "Studio Realistic" pack: Audio8 TTS + Whisper Large-v3-Turbo STT.

Covers model-path resolution (descriptor + structured download errors), the
sherpa-onnx config builders (fake module; real wheels/weights are never
required), synthesis/PCM streaming, thread capping, Whisper language/task
normalization, local-engine routing and delegation, the optional Zipformer
streaming wrapper, provider registration tables, and the combined RAM budget.
"""

import struct
import sys
import types
import wave
from pathlib import Path

import pytest

from tools.transcription_common import STT_MODEL_CATALOG
from tools.transcription_local import _resolve_local_engine
from tools.transcription_whisper_turbo import (
    MODEL_PACK_ID,
    STREAMING_SAMPLE_RATE,
    WHISPER_TURBO_SAMPLE_RATE,
    WhisperTurboRecognizer,
    WhisperTurboWeightsRequiredError,
    ZipformerStreamingRecognizer,
    ZipformerWeightsRequiredError,
    build_streaming_recognizer,
    build_whisper_turbo_recognizer,
    ensure_whisper_turbo_model_paths,
    get_whisper_turbo_models_dir,
    get_zipformer_models_dir,
    normalize_whisper_task,
    normalize_whisper_turbo_language,
    parse_whisper_turbo_result,
    release_whisper_turbo_recognizers,
    resolve_whisper_turbo_model_paths,
    resolve_zipformer_model_paths,
)
from agent.tts_audio8_realistic import (
    AUDIO8_SAMPLE_RATE,
    Audio8RealisticTTSProvider,
    Audio8WeightsRequiredError,
    build_audio8_tts_config,
    cap_inference_threads,
    ensure_audio8_model_paths,
    get_audio8_models_dir,
    resolve_audio8_model_paths,
)


# ---------------------------------------------------------------------------
# Fixtures / fakes
# ---------------------------------------------------------------------------


def _make_audio8_weights(root: Path) -> Path:
    models = root / "cache" / "models" / "audio8"
    models.mkdir(parents=True, exist_ok=True)
    (models / "model.onnx").write_bytes(b"fake-onnx")
    (models / "tokens.txt").write_text("tok 0", encoding="utf-8")
    return models


def _make_whisper_weights(root: Path, *, int8: bool = True) -> Path:
    models = root / "cache" / "models" / "whisper-turbo"
    models.mkdir(parents=True, exist_ok=True)
    suffix = ".int8.onnx" if int8 else ".onnx"
    (models / f"large-v3-turbo-encoder{suffix}").write_bytes(b"enc")
    (models / f"large-v3-turbo-decoder{suffix}").write_bytes(b"dec")
    (models / "tokens.txt").write_text("tok 0", encoding="utf-8")
    return models


def _make_zipformer_weights(root: Path) -> Path:
    models = root / "cache" / "models" / "zipformer-streaming"
    models.mkdir(parents=True, exist_ok=True)
    for stem in ("encoder", "decoder", "joiner"):
        (models / f"{stem}-epoch-99-avg-1.onnx").write_bytes(b"x")
    (models / "tokens.txt").write_text("tok 0", encoding="utf-8")
    return models


def _write_wav(path: Path, samples: list[float], rate: int = 16000) -> None:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(struct.pack(f"<{len(samples)}h", *[int(v * 32767) for v in samples]))


class _FakeGeneratedAudio:
    def __init__(self, samples, sample_rate=AUDIO8_SAMPLE_RATE):
        self.samples = samples
        self.sample_rate = sample_rate


class _FakeOfflineTts:
    instances: list["_FakeOfflineTts"] = []

    def __init__(self, config):
        self.config = config
        self.calls: list[tuple] = []
        type(self).instances.append(self)

    def generate(self, text, sid=0, speed=1.0, callback=None):
        self.calls.append((text, sid, speed))
        samples = [0.4 if i % 2 == 0 else -0.4 for i in range(4800)]
        return _FakeGeneratedAudio(samples)


class _FakeOfflineStream:
    def __init__(self, text: str = "hello world", language: str = "en"):
        self.accepted: tuple | None = None
        self.result = types.SimpleNamespace(text=text, lang=language)

    def accept_waveform(self, rate: int, samples) -> None:
        self.accepted = (rate, list(samples))


class _FakeOfflineRecognizer:
    instances: list["_FakeOfflineRecognizer"] = []
    decoded_text = "hello world"
    decoded_language = "en"

    def __init__(self, config):
        self.config = config
        self.decodes = 0
        type(self).instances.append(self)

    def create_stream(self, *args, **kwargs):
        return _FakeOfflineStream(self.decoded_text, self.decoded_language)

    def decode_stream(self, stream: _FakeOfflineStream) -> None:
        self.decodes += 1


class _FakeOnlineStream:
    def __init__(self):
        self.samples: list[float] = []
        self.pending = 0
        self.finished = False

    def accept_waveform(self, rate: int, samples) -> None:
        self.samples.extend(samples)
        self.pending += 1

    def input_finished(self) -> None:
        self.finished = True
        self.pending += 1


class _FakeOnlineRecognizer:
    last_kwargs: dict | None = None

    @classmethod
    def from_transducer(cls, **kwargs):
        cls.last_kwargs = kwargs
        return cls()

    def create_stream(self):
        return _FakeOnlineStream()

    def is_ready(self, stream: _FakeOnlineStream) -> bool:
        return stream.pending > 0

    def decode_stream(self, stream: _FakeOnlineStream) -> None:
        stream.pending -= 1

    def get_result(self, stream: _FakeOnlineStream) -> str:
        return "partial text" if stream.samples else ""


@pytest.fixture()
def fake_sherpa(monkeypatch):
    """Inject a fake sherpa_onnx module (real wheel/weights never required)."""
    _FakeOfflineTts.instances = []
    _FakeOfflineRecognizer.instances = []
    _FakeOnlineRecognizer.last_kwargs = None
    calls: dict[str, list] = {"vits": [], "tts_model": [], "tts_cfg": [],
                              "whisper": [], "model": [], "feat": [], "rec_cfg": []}

    def _recording(bucket):
        class _Cfg:
            def __init__(self, **kw):
                calls[bucket].append(kw)
                self.kw = kw
                for k, v in kw.items():
                    setattr(self, k, v)
        return _Cfg

    mod = types.ModuleType("sherpa_onnx")
    mod.OfflineTts = _FakeOfflineTts
    mod.OfflineTtsVitsModelConfig = _recording("vits")
    mod.OfflineTtsModelConfig = _recording("tts_model")
    mod.OfflineTtsConfig = _recording("tts_cfg")
    mod.OfflineWhisperModelConfig = _recording("whisper")
    mod.OfflineModelConfig = _recording("model")
    mod.FeatureExtractorConfig = _recording("feat")
    mod.OfflineRecognizerConfig = _recording("rec_cfg")
    mod.OfflineRecognizer = _FakeOfflineRecognizer
    mod.OnlineRecognizer = _FakeOnlineRecognizer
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
def _clear_caches():
    from tools import tts_tool_local
    import tools.transcription_whisper_turbo as wt

    tts_tool_local._audio8_provider_cache.clear()
    wt._recognizer_cache.clear()
    yield
    tts_tool_local._audio8_provider_cache.clear()
    wt._recognizer_cache.clear()


# ---------------------------------------------------------------------------
# Audio8: model-path resolution
# ---------------------------------------------------------------------------


class TestAudio8ModelPaths:
    def test_models_dir_defaults_to_beam_home_cache(self, beam_home):
        assert get_audio8_models_dir() == beam_home / "cache" / "models" / "audio8"

    def test_models_dir_override_from_config(self, beam_home, tmp_path):
        cfg = {"models_dir": str(tmp_path / "custom")}
        assert get_audio8_models_dir(cfg) == tmp_path / "custom"

    def test_resolve_complete_weights_optional_assets_absent(self, beam_home):
        models = _make_audio8_weights(beam_home)
        paths = resolve_audio8_model_paths(models)
        assert paths.is_complete
        assert paths.missing == ()
        assert paths.lexicon == models / "lexicon.txt"
        assert not paths.lexicon.is_file()

    def test_resolve_any_single_onnx_fallback(self, beam_home):
        models = beam_home / "cache" / "models" / "audio8"
        models.mkdir(parents=True)
        (models / "realistic-air-2026.onnx").write_bytes(b"x")
        (models / "tokens.txt").write_text("t", encoding="utf-8")
        paths = resolve_audio8_model_paths(models)
        assert paths.is_complete
        assert paths.model.name == "realistic-air-2026.onnx"

    def test_resolve_missing_reports_names(self, beam_home):
        paths = resolve_audio8_model_paths(beam_home / "cache" / "models" / "audio8")
        assert not paths.is_complete
        assert "model.onnx" in paths.missing
        assert "tokens.txt" in paths.missing

    def test_ensure_raises_structured_error(self, beam_home):
        with pytest.raises(Audio8WeightsRequiredError) as exc_info:
            ensure_audio8_model_paths(beam_home / "cache" / "models" / "audio8")
        err = exc_info.value
        assert err.pack_id == "audio8-realistic-air"
        assert err.to_dict()["error"] == "model_download_required"
        assert "audio8-realistic-air" in str(err)
        assert "tokens.txt" in err.to_dict()["missing"]


# ---------------------------------------------------------------------------
# Audio8: config + synthesis
# ---------------------------------------------------------------------------


class TestAudio8ConfigAndSynthesis:
    def test_build_config_nests_vits_and_caps_threads(self, beam_home, fake_sherpa):
        mod, calls = fake_sherpa
        models = _make_audio8_weights(beam_home)
        paths = resolve_audio8_model_paths(models)
        build_audio8_tts_config(paths, mod, num_threads=16)
        assert calls["vits"][0]["model"] == str(models / "model.onnx")
        assert calls["vits"][0]["tokens"] == str(models / "tokens.txt")
        assert calls["vits"][0]["lexicon"] == ""
        assert calls["tts_model"][0]["num_threads"] == 4
        assert calls["tts_model"][0]["provider"] == "cpu"
        assert calls["tts_model"][0]["vits"] is not None

    def test_optional_assets_are_passed_through(self, beam_home, fake_sherpa):
        mod, calls = fake_sherpa
        models = _make_audio8_weights(beam_home)
        (models / "lexicon.txt").write_text("a b", encoding="utf-8")
        (models / "espeak-ng-data").mkdir()
        (models / "dict").mkdir()
        paths = resolve_audio8_model_paths(models)
        build_audio8_tts_config(paths, mod, num_threads=2)
        kw = calls["vits"][0]
        assert kw["lexicon"] == str(models / "lexicon.txt")
        assert kw["data_dir"] == str(models / "espeak-ng-data")
        assert kw["dict_dir"] == str(models / "dict")

    def test_vocoder_overrides_only_when_configured(self, beam_home, fake_sherpa):
        mod, calls = fake_sherpa
        models = _make_audio8_weights(beam_home)
        paths = resolve_audio8_model_paths(models)
        build_audio8_tts_config(paths, mod, num_threads=2)
        assert "noise_scale" not in calls["vits"][0]
        build_audio8_tts_config(paths, mod, num_threads=2, noise_scale=0.5,
                                noise_scale_w=0.7, length_scale=1.1)
        assert calls["vits"][1]["noise_scale"] == 0.5
        assert calls["vits"][1]["noise_scale_w"] == 0.7
        assert calls["vits"][1]["length_scale"] == 1.1

    def test_cap_inference_threads_bounds(self):
        assert cap_inference_threads(0) == 1
        assert cap_inference_threads(None) == 2
        assert cap_inference_threads(4) == 4
        assert cap_inference_threads(64) == 4

    def test_synthesize_writes_wav_and_clamps_speed(self, beam_home, fake_sherpa):
        models = _make_audio8_weights(beam_home)
        provider = Audio8RealisticTTSProvider(models_dir=models)
        out = beam_home / "out.wav"
        written = provider.synthesize("Hello there", str(out), voice="air", speed=99)
        assert written == str(out)
        with wave.open(str(out), "rb") as wav:
            assert wav.getframerate() == AUDIO8_SAMPLE_RATE
            assert wav.getnframes() > 0
        engine = _FakeOfflineTts.instances[-1]
        assert engine.calls[0][0] == "Hello there"
        assert engine.calls[0][1] == 0
        assert engine.calls[0][2] == 4.0  # clamped to the supported range

    def test_unknown_voice_falls_back_to_speaker_zero(self, beam_home, fake_sherpa):
        models = _make_audio8_weights(beam_home)
        provider = Audio8RealisticTTSProvider(models_dir=models)
        provider.synthesize("hi", str(beam_home / "v.wav"), voice="alloy")
        assert _FakeOfflineTts.instances[-1].calls[0][1] == 0

    def test_release_drops_resident_engine(self, beam_home, fake_sherpa):
        models = _make_audio8_weights(beam_home)
        provider = Audio8RealisticTTSProvider(models_dir=models)
        provider.warm()
        assert provider._engine is not None
        provider.release()
        assert provider._engine is None

    def test_stream_pcm_and_wav(self, beam_home, fake_sherpa):
        models = _make_audio8_weights(beam_home)
        provider = Audio8RealisticTTSProvider(models_dir=models)
        chunks = list(provider.stream("Stream me", format="pcm"))
        pcm = b"".join(chunks)
        assert pcm
        assert len(pcm) % 2 == 0
        wav_bytes = b"".join(provider.stream("Wrap me", format="wav"))
        assert wav_bytes[:4] == b"RIFF"

    def test_stream_rejects_other_formats(self, beam_home, fake_sherpa):
        models = _make_audio8_weights(beam_home)
        provider = Audio8RealisticTTSProvider(models_dir=models)
        with pytest.raises(ValueError):
            list(provider.stream("x", format="mp3"))


# ---------------------------------------------------------------------------
# Audio8: registration wiring
# ---------------------------------------------------------------------------


class TestAudio8Registration:
    def test_builtin_tables_include_audio8_alias(self):
        from agent import tts_registry
        from tools.tts_command_provider import BUILTIN_TTS_PROVIDERS
        from tools.tts_tool import _BUILTIN_DISPATCH, _BUILTIN_REQUIREMENTS, _FFMPEG_OPUS_PROVIDERS
        from tools.tts_tool_delivery import PROVIDER_MAX_TEXT_LENGTH

        for name in ("audio8", "studio-realistic"):
            assert name in BUILTIN_TTS_PROVIDERS
            assert name in _BUILTIN_DISPATCH
            assert name in _BUILTIN_REQUIREMENTS
            assert name in _FFMPEG_OPUS_PROVIDERS
            assert PROVIDER_MAX_TEXT_LENGTH[name] > 0
        assert tts_registry._BUILTIN_NAMES == BUILTIN_TTS_PROVIDERS

    def test_generate_audio8_tts_uses_pack_alias_section(self, tmp_path):
        from tools import tts_tool_local as local

        class _Provider:
            def __init__(self):
                self.calls = []

            def synthesize(self, text, output_path, voice=None, speed=None, format="wav"):
                self.calls.append((text, output_path, voice, speed))
                Path(output_path).parent.mkdir(parents=True, exist_ok=True)
                _write_wav(Path(output_path), [0.0, 0.1], AUDIO8_SAMPLE_RATE)
                return output_path

        provider = _Provider()
        original = local._load_audio8_provider_for_config
        try:
            local._load_audio8_provider_for_config = (
                lambda cfg: (provider, local._audio8_section(cfg)))
            out = local._generate_audio8_tts(
                "hello", str(tmp_path / "x.wav"), {"studio-realistic": {"voice": "air"}})
        finally:
            local._load_audio8_provider_for_config = original
        assert out.endswith("x.wav")
        assert provider.calls[0][2] == "air"


# ---------------------------------------------------------------------------
# Whisper Large-v3-Turbo
# ---------------------------------------------------------------------------


class TestWhisperTurboModelPaths:
    def test_models_dir_defaults(self, beam_home):
        assert get_whisper_turbo_models_dir() == beam_home / "cache" / "models" / "whisper-turbo"

    def test_resolve_int8_pack(self, beam_home):
        models = _make_whisper_weights(beam_home, int8=True)
        paths = resolve_whisper_turbo_model_paths(models)
        assert paths.is_complete
        assert paths.encoder.name == "large-v3-turbo-encoder.int8.onnx"
        assert paths.decoder.name == "large-v3-turbo-decoder.int8.onnx"

    def test_resolve_non_quantized_fallback(self, beam_home):
        models = _make_whisper_weights(beam_home, int8=False)
        paths = resolve_whisper_turbo_model_paths(models)
        assert paths.is_complete
        assert paths.encoder.name == "large-v3-turbo-encoder.onnx"

    def test_missing_pack_reports_structured_error(self, beam_home):
        with pytest.raises(WhisperTurboWeightsRequiredError) as exc_info:
            ensure_whisper_turbo_model_paths(beam_home / "cache" / "models" / "whisper-turbo")
        err = exc_info.value
        assert err.pack_id == "whisper-large-v3-turbo-int8"
        assert err.to_dict()["error"] == "model_download_required"
        assert set(err.to_dict()["missing"]) == {
            "large-v3-turbo-encoder.int8.onnx", "large-v3-turbo-decoder.int8.onnx", "tokens.txt"}


class TestWhisperTurboConfig:
    def test_language_normalization(self):
        assert normalize_whisper_turbo_language(None) == ""
        assert normalize_whisper_turbo_language("auto") == ""
        assert normalize_whisper_turbo_language("English") == "en"
        assert normalize_whisper_turbo_language("pt-BR") == "pt"
        assert normalize_whisper_turbo_language("yue") == "yue"
        assert normalize_whisper_turbo_language("not a language") == ""

    def test_task_normalization(self):
        assert normalize_whisper_task(None) == "transcribe"
        assert normalize_whisper_task("translate") == "translate"
        assert normalize_whisper_task("TRANSCRIBE") == "transcribe"
        assert normalize_whisper_task("bogus") == "transcribe"

    def test_build_recognizer_nests_whisper_config(self, beam_home, fake_sherpa):
        mod, calls = fake_sherpa
        models = _make_whisper_weights(beam_home)
        paths = resolve_whisper_turbo_model_paths(models)
        build_whisper_turbo_recognizer(paths, mod, language="english", task="translate", num_threads=6)
        whisper = calls["whisper"][0]
        assert whisper["encoder"] == str(models / "large-v3-turbo-encoder.int8.onnx")
        assert whisper["decoder"] == str(models / "large-v3-turbo-decoder.int8.onnx")
        assert whisper["language"] == "en"
        assert whisper["task"] == "translate"
        assert whisper["tail_paddings"] == -1
        assert calls["model"][0]["whisper"] is not None
        assert calls["model"][0]["tokens"] == str(models / "tokens.txt")
        assert calls["model"][0]["num_threads"] == 6
        assert calls["feat"][0] == {"sampling_rate": WHISPER_TURBO_SAMPLE_RATE, "feature_dim": 80}

    def test_parse_result_handles_missing_attrs(self):
        stream = types.SimpleNamespace(result=types.SimpleNamespace(text=" hi ", lang="de"))
        assert parse_whisper_turbo_result(stream) == {"text": "hi", "language": "de"}
        assert parse_whisper_turbo_result(types.SimpleNamespace(result=None))["text"] == ""
        assert parse_whisper_turbo_result("plain text") == {"text": "plain text", "language": "auto"}


class TestWhisperTurboRecognizer:
    def test_transcribe_uses_16k_audio_and_returns_language(self, beam_home, fake_sherpa, tmp_path):
        models = _make_whisper_weights(beam_home)
        wav = tmp_path / "speech.wav"
        _write_wav(wav, [0.0] * 1600)
        _FakeOfflineRecognizer.decoded_text = "studio transcript"
        _FakeOfflineRecognizer.decoded_language = "en"
        recognizer = WhisperTurboRecognizer(models_dir=models)
        parsed = recognizer.transcribe(str(wav))
        assert parsed == {"text": "studio transcript", "language": "en"}
        engine = _FakeOfflineRecognizer.instances[-1]
        assert engine.decodes == 1

    def test_cache_reuses_and_release_clears(self, beam_home, fake_sherpa):
        from tools.transcription_whisper_turbo import (
            get_whisper_turbo_recognizer, release_whisper_turbo_recognizers)

        models = _make_whisper_weights(beam_home)
        first = get_whisper_turbo_recognizer(models_dir=models)
        second = get_whisper_turbo_recognizer(models_dir=models)
        assert first is second
        assert release_whisper_turbo_recognizers() == 1
        assert get_whisper_turbo_recognizer(models_dir=models) is not first

    def test_is_available_reflects_weights(self, beam_home, fake_sherpa):
        models = _make_whisper_weights(beam_home)
        assert WhisperTurboRecognizer(models_dir=models).is_available()
        assert not WhisperTurboRecognizer(models_dir=beam_home / "nope").is_available()


class TestWhisperTurboRouting:
    def test_engine_resolution(self):
        assert _resolve_local_engine("whisper-turbo", {}) == "whisper-turbo"
        assert _resolve_local_engine("whisper-large-v3-turbo", {}) == "whisper-turbo"
        assert _resolve_local_engine("base", {"engine": "whisper-turbo"}) == "whisper-turbo"
        # Plain faster-whisper names stay on the classic path.
        assert _resolve_local_engine("turbo", {}) == "whisper"
        assert _resolve_local_engine("large-v3-turbo", {}) == "whisper"
        assert _resolve_local_engine("base", {}) == "whisper"

    def test_catalog_includes_whisper_turbo(self):
        assert "whisper-turbo" in STT_MODEL_CATALOG["local"]

    def test_transcribe_local_delegates_to_whisper_turbo(self, monkeypatch, tmp_path):
        from tools import transcription_tools

        wav = tmp_path / "x.wav"
        _write_wav(wav, [0.0] * 160)
        calls: list[tuple] = []

        def _fake_turbo(file_path, model_name, *, language=None, prompt=None):
            calls.append((file_path, model_name, language, prompt))
            return {"success": True, "transcript": "ok", "provider": "whisper-turbo"}

        monkeypatch.setattr(transcription_tools, "_load_stt_config", dict)
        monkeypatch.setattr(transcription_tools, "_transcribe_whisper_turbo", _fake_turbo)
        monkeypatch.setattr(
            transcription_tools, "_transcribe_sensevoice",
            lambda *a, **k: pytest.fail("sensevoice path must not run for whisper-turbo"))

        result = transcription_tools._transcribe_local(str(wav), "whisper-turbo", language="de")
        assert result["provider"] == "whisper-turbo"
        assert calls == [(str(wav), "whisper-turbo", "de", None)]


# ---------------------------------------------------------------------------
# Zipformer live streaming (optional)
# ---------------------------------------------------------------------------


class TestZipformerStreaming:
    def test_models_dir_defaults(self, beam_home):
        assert get_zipformer_models_dir() == beam_home / "cache" / "models" / "zipformer-streaming"

    def test_missing_pack_reports_structured_error(self, beam_home):
        with pytest.raises(ZipformerWeightsRequiredError) as exc_info:
            from tools.transcription_whisper_turbo import ensure_zipformer_model_paths

            ensure_zipformer_model_paths(beam_home / "cache" / "models" / "zipformer-streaming")
        assert exc_info.value.pack_id == "sherpa-onnx-streaming-zipformer-en-2023-06-26"
        assert "encoder-epoch-99-avg-1.int8.onnx" in exc_info.value.missing

    def test_build_streaming_recognizer_kwargs(self, beam_home, fake_sherpa):
        models = _make_zipformer_weights(beam_home)
        paths = resolve_zipformer_model_paths(models)
        build_streaming_recognizer(paths, fake_sherpa[0], num_threads=2)
        kwargs = _FakeOnlineRecognizer.last_kwargs
        assert kwargs["tokens"] == str(models / "tokens.txt")
        assert kwargs["encoder"] == str(models / "encoder-epoch-99-avg-1.onnx")
        assert kwargs["joiner"] == str(models / "joiner-epoch-99-avg-1.onnx")
        assert kwargs["sample_rate"] == STREAMING_SAMPLE_RATE
        assert kwargs["provider"] == "cpu"

    def test_accept_pcm_returns_partial_then_final(self, beam_home, fake_sherpa):
        models = _make_zipformer_weights(beam_home)
        recognizer = ZipformerStreamingRecognizer(models_dir=models)
        stream = recognizer.create_stream()
        partial = recognizer.accept_pcm(stream, struct.pack("<4h", 1000, 2000, 3000, 4000))
        assert partial == "partial text"
        assert len(stream.samples) == 4
        final = recognizer.finalize(stream)
        assert final == "partial text"
        assert stream.finished


# ---------------------------------------------------------------------------
# Studio Realistic pack footprint
# ---------------------------------------------------------------------------


class TestStudioPackFootprint:
    def test_total_resident_ram_under_budget(self):
        from agent import tts_audio8_realistic
        from tools import transcription_whisper_turbo, vad_sherpa

        total = (
            tts_audio8_realistic.RESIDENT_RAM_MB
            + transcription_whisper_turbo.RESIDENT_RAM_MB
            + vad_sherpa.RESIDENT_RAM_MB
        )
        assert total < 2560, f"Studio Realistic pack needs {total}MB resident, budget is 2.5GB"
        # Audio8 + Whisper Turbo + Silero VAD all fit one 2.5GB envelope.
        assert transcription_whisper_turbo.MODEL_SIZE_MB + tts_audio8_realistic.MODEL_SIZE_MB < 2560
