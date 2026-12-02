"""Tests for Kokoro v1.0 via sherpa-onnx (offline TTS with Piper fallback).

Covers model-config resolution, voice listing, mocked synthesis/streaming, the
structured ModelDownloadRequiredError (pack 'kokoro-v1.0'), tool dispatch, and
the bounded-RAM release path. The sherpa-onnx bindings are stubbed because CI
venvs may lack the wheel and the real weights are never downloaded in tests.
"""

import json
import struct
import sys
import types
import wave
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from agent.tts_kokoro_sherpa import (
    KOKORO_SAMPLE_RATE,
    MODEL_PACK_ID,
    KokoroSherpaTTSProvider,
    ModelDownloadRequiredError,
    build_kokoro_sherpa_config,
    ensure_kokoro_model_paths,
    extract_audio_samples,
    get_kokoro_models_dir,
    resolve_kokoro_model_paths,
)


# ---------------------------------------------------------------------------
# Fixtures / fakes
# ---------------------------------------------------------------------------


def _make_weights(root: Path) -> Path:
    models = root / "cache" / "models" / "kokoro"
    models.mkdir(parents=True, exist_ok=True)
    (models / "kokoro-v1.0.onnx").write_bytes(b"fake-onnx")
    (models / "voices.bin").write_bytes(b"fake-voices")
    (models / "tokens.txt").write_text("t o k", encoding="utf-8")
    (models / "espeak-ng-data").mkdir(exist_ok=True)
    (models / "espeak-ng-data" / "phondata").write_bytes(b"x")
    return models


class _FakeGeneratedAudio:
    def __init__(self, samples, sample_rate=24000):
        self.samples = samples
        self.sample_rate = sample_rate


class _FakeOfflineTts:
    """Stand-in for sherpa_onnx.OfflineTts; records generate calls."""

    instances: list["_FakeOfflineTts"] = []

    def __init__(self, config):
        self.config = config
        self.calls: list[tuple] = []
        type(self).instances.append(self)

    def generate(self, text, sid=0, speed=1.0, callback=None):
        self.calls.append((text, sid, speed))
        # 0.5s of alternating +/-0.5 float samples -> non-trivial PCM.
        samples = [0.5 if i % 2 == 0 else -0.5 for i in range(12000)]
        return _FakeGeneratedAudio(samples, sample_rate=24000)

    @property
    def sample_rate(self):
        return 24000


@pytest.fixture()
def fake_sherpa(monkeypatch):
    """Inject a fake sherpa_onnx module (real wheel is never required)."""
    _FakeOfflineTts.instances = []

    calls: dict[str, list] = {"kokoro": [], "model": [], "tts_config": [], "tts": []}

    class _KokoroCfg:
        def __init__(self, **kw):
            calls["kokoro"].append(kw)
            self.kw = kw
            for k, v in kw.items():
                setattr(self, k, v)

    class _ModelCfg:
        def __init__(self, **kw):
            calls["model"].append(kw)
            self.kw = kw
            for k, v in kw.items():
                setattr(self, k, v)

    class _TtsCfg:
        def __init__(self, **kw):
            calls["tts_config"].append(kw)
            self.kw = kw
            for k, v in kw.items():
                setattr(self, k, v)

    mod = types.ModuleType("sherpa_onnx")
    mod.OfflineTts = _FakeOfflineTts
    mod.OfflineTtsKokoroModelConfig = _KokoroCfg  # type: ignore[attr-defined]
    mod.OfflineTtsModelConfig = _ModelCfg  # type: ignore[attr-defined]
    mod.OfflineTtsConfig = _TtsCfg  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sherpa_onnx", mod)
    # Silence Piper fallback: piper is not importable in the fake env.
    monkeypatch.setattr(KokoroSherpaTTSProvider, "_is_piper_available", staticmethod(lambda: False))
    return mod, calls


@pytest.fixture()
def beam_home(tmp_path, monkeypatch):
    home = tmp_path / "beamhome"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    # No profile override leaks between tests.
    try:
        from beam_constants import set_beam_home_override

        token = set_beam_home_override(None)
        yield home
        from beam_constants import reset_beam_home_override

        reset_beam_home_override(token)
    except Exception:
        yield home


@pytest.fixture(autouse=True)
def _clear_kokoro_cache():
    from tools import tts_tool_local

    tts_tool_local._kokoro_provider_cache.clear()
    yield
    tts_tool_local._kokoro_provider_cache.clear()


# ---------------------------------------------------------------------------
# Model-config resolution
# ---------------------------------------------------------------------------


class TestModelConfigResolution:
    def test_models_dir_defaults_to_beam_home_cache(self, beam_home):
        assert get_kokoro_models_dir() == beam_home / "cache" / "models" / "kokoro"

    def test_models_dir_override_from_config(self, beam_home, tmp_path):
        cfg = {"models_dir": str(tmp_path / "custom")}
        assert get_kokoro_models_dir(cfg) == tmp_path / "custom"

    def test_resolve_complete_weights(self, beam_home):
        models = _make_weights(beam_home)
        paths = resolve_kokoro_model_paths(models)
        assert paths.is_complete
        assert paths.missing == ()
        assert ensure_kokoro_model_paths(models).is_complete

    def test_resolve_missing_reports_missing_names(self, beam_home):
        paths = resolve_kokoro_model_paths(beam_home / "cache" / "models" / "kokoro")
        assert not paths.is_complete
        assert "kokoro-v1.0.onnx" in paths.missing
        assert "voices.bin" in paths.missing
        assert "tokens.txt" in paths.missing
        assert "espeak-ng-data" in paths.missing

    def test_ensure_raises_structured_error(self, beam_home):
        with pytest.raises(ModelDownloadRequiredError) as exc_info:
            ensure_kokoro_model_paths(beam_home / "cache" / "models" / "kokoro")
        err = exc_info.value
        assert err.pack_id == "kokoro-v1.0"
        assert MODEL_PACK_ID == "kokoro-v1.0"
        assert "kokoro-v1.0" in str(err)
        assert "kokoro-v1.0.onnx" in str(err)
        assert str(beam_home / "cache" / "models" / "kokoro") in str(err)
        assert err.to_dict()["pack_id"] == "kokoro-v1.0"
        assert "kokoro-v1.0.onnx" in err.to_dict()["missing"]

    def test_build_config_uses_kokoro_classes(self, beam_home, fake_sherpa, tmp_path):
        mod, calls = fake_sherpa
        models = _make_weights(beam_home)
        paths = resolve_kokoro_model_paths(models)
        cfg = build_kokoro_sherpa_config(paths, mod, voice="af_bella")
        assert calls["kokoro"], calls
        kw = calls["kokoro"][0]
        assert kw["model"] == str(models / "kokoro-v1.0.onnx")
        assert kw["voices"] == str(models / "voices.bin")
        assert kw["tokens"] == str(models / "tokens.txt")
        assert kw["data_dir"] == str(models / "espeak-ng-data")
        # kokoro config must be nested in the model config the engine consumes.
        assert calls["model"][0]["kokoro"] is not None
        assert calls["tts_config"][0]["model"] is not None
        assert cfg is not None

    def test_partial_weights_still_raises(self, beam_home):
        models = beam_home / "cache" / "models" / "kokoro"
        models.mkdir(parents=True)
        (models / "kokoro-v1.0.onnx").write_bytes(b"x")
        with pytest.raises(ModelDownloadRequiredError) as exc_info:
            ensure_kokoro_model_paths(models)
        assert set(exc_info.value.missing) == {"voices.bin", "tokens.txt", "espeak-ng-data"}


# ---------------------------------------------------------------------------
# Voice listing
# ---------------------------------------------------------------------------


class TestVoiceListing:
    def test_list_voices_contains_required_profiles(self, beam_home):
        provider = KokoroSherpaTTSProvider()
        voices = provider.list_voices()
        ids = {v["id"] for v in voices}
        for expected in ("af_bella", "af_sarah", "am_adam", "am_michael", "bf_emma", "bm_george"):
            assert expected in ids, expected
        for entry in voices:
            assert isinstance(entry["id"], str) and entry["id"]
            # Contract: id required; display/language/gender are expected metadata.
            assert isinstance(entry.get("display"), str) and entry["display"]
        assert provider.default_voice() == "af_bella"

    def test_list_models_single_pack(self, beam_home):
        provider = KokoroSherpaTTSProvider()
        assert provider.list_models() == [{"id": "kokoro-v1.0", "display": "Kokoro v1.0 (82M)"}]
        assert provider.default_model() == "kokoro-v1.0"

    def test_streams_pcm_24khz(self, beam_home):
        provider = KokoroSherpaTTSProvider()
        assert provider.streams_pcm is True
        assert provider.stream_sample_rate == 24000
        assert KOKORO_SAMPLE_RATE == 24000
        assert provider.name == "kokoro"

    def test_unknown_voice_raises_value_error(self, beam_home, fake_sherpa):
        _make_weights(beam_home)
        provider = KokoroSherpaTTSProvider()
        with pytest.raises(ValueError, match="Unknown Kokoro voice"):
            provider._voice_to_sid("nope_not_a_voice")

    def test_voice_sids_unique_and_stable(self, beam_home):
        provider = KokoroSherpaTTSProvider()
        sids = [v["sid"] for v in provider.list_voices()]
        assert len(sids) == len(set(sids))
        assert provider._voice_to_sid("af_bella") == provider._voice_to_sid(None)
        assert provider._voice_to_sid("am_adam") != provider._voice_to_sid("af_bella")


# ---------------------------------------------------------------------------
# Mock synthesis / streaming
# ---------------------------------------------------------------------------


class TestMockSynthesis:
    def _read_wav_stats(self, path: Path):
        with wave.open(str(path), "rb") as wav:
            return {
                "channels": wav.getnchannels(),
                "width": wav.getsampwidth(),
                "rate": wav.getframerate(),
                "frames": wav.getnframes(),
            }

    def test_synthesize_writes_valid_wav(self, beam_home, fake_sherpa, tmp_path):
        _make_weights(beam_home)
        provider = KokoroSherpaTTSProvider()
        out = str(tmp_path / "out.wav")
        written = provider.synthesize("hello", out, voice="af_bella", speed=1.0, format="wav")
        assert written == out
        assert Path(out).is_file()
        stats = self._read_wav_stats(Path(out))
        assert stats["rate"] == 24000
        assert stats["channels"] == 1
        assert stats["width"] == 2
        assert stats["frames"] == 12000
        # Engine saw the requested voice/speed.
        assert _FakeOfflineTts.instances[-1].calls[0][0] == "hello"
        assert _FakeOfflineTts.instances[-1].calls[0][2] == 1.0

    def test_synthesize_missing_weights_raises_structured(self, beam_home, fake_sherpa, tmp_path):
        provider = KokoroSherpaTTSProvider(config={"kokoro": {"fallback": "none"}})
        with pytest.raises(ModelDownloadRequiredError) as exc_info:
            provider.synthesize("hi", str(tmp_path / "o.wav"), format="wav")
        assert exc_info.value.pack_id == "kokoro-v1.0"

    def test_engine_cached_and_release_frees(self, beam_home, fake_sherpa, tmp_path):
        _make_weights(beam_home)
        provider = KokoroSherpaTTSProvider()
        assert provider._engine is None
        provider.synthesize("one", str(tmp_path / "a.wav"), format="wav")
        engine = provider._engine
        assert engine is not None
        count_after_first = len(_FakeOfflineTts.instances)
        provider.synthesize("two", str(tmp_path / "b.wav"), format="wav")
        assert provider._engine is engine  # reused, not re-created
        assert len(_FakeOfflineTts.instances) == count_after_first
        # 2 calls on one engine (thread-safe generate serialization).
        assert len(engine.calls) == 2
        provider.release()
        assert provider._engine is None
        provider.synthesize("three", str(tmp_path / "c.wav"), format="wav")
        assert provider._engine is not None
        assert provider._engine is not engine

    def test_stream_yields_pcm_bytes(self, beam_home, fake_sherpa):
        _make_weights(beam_home)
        provider = KokoroSherpaTTSProvider()
        chunks = list(provider.stream("stream me", voice="am_adam", format="pcm"))
        assert chunks and all(isinstance(c, bytes) for c in chunks)
        total = b"".join(chunks)
        assert len(total) == 12000 * 2
        # Spot-check PCM conversion: first sample 0.5 -> 16383.
        first = struct.unpack_from("<h", total, 0)[0]
        assert first == 16383

    def test_extract_samples_handles_generated_audio(self):
        samples, rate = extract_audio_samples(_FakeGeneratedAudio([0.1, -0.2], 24000))
        assert samples == pytest.approx([0.1, -0.2])
        assert rate == 24000

    def test_is_available_reflects_weights(self, beam_home, fake_sherpa):
        provider = KokoroSherpaTTSProvider()
        assert provider.is_available() is False
        _make_weights(beam_home)
        assert provider.is_available() is True

    def test_warm_no_raise_when_weights_missing(self, beam_home, fake_sherpa):
        provider = KokoroSherpaTTSProvider()
        provider.warm()  # best-effort: must not raise


# ---------------------------------------------------------------------------
# Tool dispatch / lifecycle
# ---------------------------------------------------------------------------


class TestToolDispatch:
    def test_kokoro_is_builtin(self):
        from tools.tts_command_provider import BUILTIN_TTS_PROVIDERS
        from tools.tts_tool import _BUILTIN_REQUIREMENTS

        assert "kokoro" in BUILTIN_TTS_PROVIDERS
        assert "kokoro" in _BUILTIN_REQUIREMENTS

    def test_dispatch_generates_mp3_via_wav_sidecar(
        self, beam_home, fake_sherpa, tmp_path, monkeypatch
    ):
        _make_weights(beam_home)
        from tools import tts_tool

        cfg = {"provider": "kokoro", "kokoro": {"voice": "af_bella", "speed": 1.0}}
        monkeypatch.setattr(tts_tool, "_load_tts_config", lambda: cfg)
        # ffmpeg absent -> wav bytes land at .mp3 path (playable); path exists.
        result = json.loads(
            tts_tool.text_to_speech_tool(text="hello world", output_path=str(tmp_path / "clip.mp3"))
        )
        assert result["success"] is True, result
        assert result["provider"] == "kokoro"
        assert Path(result["file_path"]).exists()

    def test_missing_weights_surfaces_download_error(
        self, beam_home, fake_sherpa, tmp_path, monkeypatch
    ):
        from tools import tts_tool

        cfg = {"provider": "kokoro", "kokoro": {"fallback": "none"}}
        monkeypatch.setattr(tts_tool, "_load_tts_config", lambda: cfg)
        result = json.loads(tts_tool.text_to_speech_tool(text="hi", output_path=str(tmp_path / "c.mp3")))
        assert result["success"] is False
        assert "kokoro-v1.0" in result["error"]

    def test_release_clears_resident_provider(self, beam_home, fake_sherpa, tmp_path):
        from tools import tts_tool_local
        from tools.tts_tool_lifecycle import release_tts_provider

        _make_weights(beam_home)
        tts_tool_local._generate_kokoro_tts("hi", str(tmp_path / "x.wav"), {"kokoro": {}})
        assert len(tts_tool_local._kokoro_provider_cache) == 1
        result = release_tts_provider("kokoro")
        assert result["released"] >= 1
        assert len(tts_tool_local._kokoro_provider_cache) == 0

    def test_check_requirements_true_when_sherpa_installed(self, monkeypatch):
        from tools import tts_tool

        monkeypatch.setattr(tts_tool, "_load_tts_config", lambda: {"provider": "kokoro"})
        monkeypatch.setattr(tts_tool, "_check_kokoro_available", lambda: True)
        assert tts_tool.check_tts_requirements() is True

    def test_check_requirements_false_when_sherpa_missing(self, monkeypatch):
        from tools import tts_tool

        monkeypatch.setattr(tts_tool, "_load_tts_config", lambda: {"provider": "kokoro"})
        monkeypatch.setattr(tts_tool, "_check_kokoro_available", lambda: False)
        assert tts_tool.check_tts_requirements() is False

    def test_piper_fallback_when_weights_missing(
        self, beam_home, fake_sherpa, tmp_path, monkeypatch
    ):
        """With Piper importable, the provider falls back instead of raising."""
        from tools import tts_tool_local

        provider = KokoroSherpaTTSProvider(config={"kokoro": {"fallback": "piper"}})
        # Simulate piper present; _synthesize_with_piper delegates to _generate_piper_tts.
        monkeypatch.setattr(KokoroSherpaTTSProvider, "_is_piper_available", staticmethod(lambda: True))

        def _fake_piper(text, out_path, cfg):
            from agent.tts_kokoro_sherpa import write_wav_file

            return write_wav_file([0.1] * 4800, 24000, out_path)

        monkeypatch.setattr(tts_tool_local, "_generate_piper_tts", _fake_piper)
        out = str(tmp_path / "fb.wav")
        written = provider.synthesize("hi", out, format="wav")
        assert written == out
        assert Path(out).exists()
