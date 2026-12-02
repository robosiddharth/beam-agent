"""Free / zero-key speech mode: Edge voice catalog + retry, native Windows SAPI, engine ladder.

Covers the 100% free online speech path:
  * the curated Edge Neural voice catalog, short aliases and unknown-id pass-through;
  * Edge transport retry/backoff (bounded, only transport failures);
  * the native Windows SAPI provider (rate mapping, voice resolution, sidecar-driven synthesis);
  * the built-in engine ladder Edge → NeuTTS → Windows SAPI and the live Edge → SAPI retry.
"""

import asyncio
import json
import types

import pytest

from tools.tts_tool_providers import (
    DEFAULT_EDGE_VOICE,
    EDGE_VOICE_ALIASES,
    _is_retryable_edge_error,
    _save_edge_audio,
    list_edge_voices,
    resolve_edge_voice,
)
from tools.tts_tool_windows import (
    _sapi_rate,
    resolve_sapi_voice,
    sapi_available,
    synthesize_sapi,
)


# ---------------------------------------------------------------------------
# Edge voice catalog
# ---------------------------------------------------------------------------

class TestEdgeVoiceCatalog:

    @pytest.mark.parametrize("alias, expected", [
        ("jenny", "en-US-JennyNeural"),
        ("Guy", "en-US-GuyNeural"),
        ("sonia", "en-GB-SoniaNeural"),
        ("alvaro", "es-ES-AlvaroNeural"),
        ("denise", "fr-FR-DeniseNeural"),
        ("  xiaoxiao  ", "zh-CN-XiaoxiaoNeural"),
    ])
    def test_alias_resolves_to_canonical_voice(self, alias, expected):
        assert resolve_edge_voice(alias) == expected
        assert expected in list_edge_voices()

    @pytest.mark.parametrize("voice", [
        "en-US-AriaNeural",
        "en-us-ariaNEURAL",
        "de-DE-KatjaNeural",
        "ja-JP-NanamiNeural",
    ])
    def test_curated_ids_are_cased_canonically(self, voice):
        resolved = resolve_edge_voice(voice)
        assert resolved in list_edge_voices()
        assert resolved.lower() == voice.lower()

    def test_well_formed_unknown_id_passes_through(self):
        """The service catalog is 400+ voices; a valid id outside the curated list still works."""
        assert resolve_edge_voice("xx-YY-CustomNeural") == "xx-YY-CustomNeural"

    @pytest.mark.parametrize("junk", ["", None, "not a voice!!", "definitely-not-a-voice"])
    def test_junk_falls_back_to_default(self, junk):
        assert resolve_edge_voice(junk) == DEFAULT_EDGE_VOICE

    def test_every_alias_targets_a_curated_voice(self):
        curated = {voice.lower() for voice in list_edge_voices()}
        for alias, voice in EDGE_VOICE_ALIASES.items():
            assert voice.lower() in curated, f"alias {alias!r} -> uncurated {voice!r}"

    def test_list_is_sorted_and_deduplicated(self):
        voices = list_edge_voices()
        assert voices == sorted(set(voices))


# ---------------------------------------------------------------------------
# Edge retry / backoff
# ---------------------------------------------------------------------------

class _FakeEdgeModule:
    """Minimal stand-in for ``edge_tts``: records calls, replays scripted outcomes."""

    def __init__(self, outcomes):
        self.calls = []
        self._outcomes = list(outcomes)
        outer = self

        class Communicate:
            def __init__(self, text, **kwargs):
                self.text = text
                self.kwargs = kwargs

            async def save(self, path):
                outer.calls.append((self.text, self.kwargs, path))
                outcome = outer._outcomes.pop(0) if outer._outcomes else None
                if outcome is not None:
                    raise outcome

        self.Communicate = Communicate


def _run_save(edge_module, monkeypatch, text="Hello", path="out.mp3"):
    monkeypatch.setattr("tools.tts_tool_providers.EDGE_TTS_RETRY_BASE_SECONDS", 0)
    monkeypatch.setattr("tools.tts_tool_providers.EDGE_TTS_MAX_ATTEMPTS", 3)
    asyncio.run(_save_edge_audio(edge_module, text, path, {"voice": "en-US-AriaNeural"}))


class TestEdgeRetry:

    def test_transport_drop_is_retried_then_succeeds(self, monkeypatch):
        edge = _FakeEdgeModule([ConnectionError("reset"), TimeoutError(), None])
        _run_save(edge, monkeypatch)
        assert len(edge.calls) == 3

    def test_bounded_attempts_then_raises(self, monkeypatch):
        edge = _FakeEdgeModule([ConnectionError("down")] * 3)
        with pytest.raises(ConnectionError):
            _run_save(edge, monkeypatch)
        assert len(edge.calls) == 3

    def test_config_error_is_not_retried(self, monkeypatch):
        edge = _FakeEdgeModule([ValueError("invalid voice")])
        with pytest.raises(ValueError):
            _run_save(edge, monkeypatch)
        assert len(edge.calls) == 1

    @pytest.mark.parametrize("exc, retryable", [
        (ConnectionError("x"), True),
        (TimeoutError("x"), True),
        (OSError("socket"), True),
        (FileNotFoundError("x"), False),
        (PermissionError("x"), False),
        (ValueError("x"), False),
        (KeyError("x"), False),
    ])
    def test_retry_classification(self, exc, retryable):
        assert _is_retryable_edge_error(exc) is retryable

    def test_edge_client_errors_are_retryable_by_class_name(self):
        """``edge_tts`` lazily imports aiohttp; transport errors are matched by class name."""

        class WebSocketError(Exception):
            pass

        class ClientError(Exception):
            pass

        class SkewAdjustmentError(Exception):
            pass

        assert _is_retryable_edge_error(WebSocketError())
        assert _is_retryable_edge_error(ClientError())
        assert _is_retryable_edge_error(SkewAdjustmentError())


class TestEdgeGeneration:

    def _generate(self, monkeypatch, tts_config, tmp_path):
        edge = _FakeEdgeModule([])
        monkeypatch.setattr("tools.tts_tool._import_edge_tts", lambda: edge)
        from tools.tts_tool import _generate_edge_tts

        asyncio.run(_generate_edge_tts("Hello", str(tmp_path / "out.mp3"), tts_config))
        return edge

    def test_alias_and_rate_reach_the_service(self, monkeypatch, tmp_path):
        edge = self._generate(monkeypatch, {"edge": {"voice": "jenny", "speed": 1.5}}, tmp_path)
        _text, kwargs, _path = edge.calls[0]
        assert kwargs["voice"] == "en-US-JennyNeural"
        assert kwargs["rate"] == "+50%"

    def test_default_speed_sends_no_rate(self, monkeypatch, tmp_path):
        edge = self._generate(monkeypatch, {"edge": {"voice": "Aria"}}, tmp_path)
        assert "rate" not in edge.calls[0][1]


# ---------------------------------------------------------------------------
# Native Windows SAPI
# ---------------------------------------------------------------------------

class TestSapiRate:

    @pytest.mark.parametrize("speed, expected", [
        (1.0, 0),
        (1.5, 5),
        (0.5, -5),
        (2.0, 10),
        (0.1, -9),
        (3.0, 10),
        (0.0, -10),
        (None, 0),
        ("fast", 0),
    ])
    def test_multiplier_maps_onto_sapi_scale(self, speed, expected):
        assert _sapi_rate(speed) == expected


class TestSapiVoiceResolution:

    VOICES = ["Microsoft David Desktop", "Microsoft Zira Desktop", "Microsoft Hazel Desktop"]

    @pytest.fixture(autouse=True)
    def _installed(self, monkeypatch):
        monkeypatch.setattr("tools.tts_tool_windows.list_sapi_voices", lambda *a, **k: list(self.VOICES))

    def test_empty_prefers_zira(self):
        assert resolve_sapi_voice("") == "Microsoft Zira Desktop"

    def test_exact_match_is_case_insensitive(self):
        assert resolve_sapi_voice("microsoft david desktop") == "Microsoft David Desktop"

    def test_substring_match(self):
        assert resolve_sapi_voice("Hazel") == "Microsoft Hazel Desktop"

    def test_unknown_falls_back_to_installed_default(self):
        assert resolve_sapi_voice("No Such Voice") == "Microsoft Zira Desktop"

    def test_no_installed_voices_yields_empty(self, monkeypatch):
        monkeypatch.setattr("tools.tts_tool_windows.list_sapi_voices", lambda *a, **k: [])
        assert resolve_sapi_voice("Zira") == ""


class TestSapiSynthesis:

    def _patch_host(self, monkeypatch, *, recorded, returncode=0):
        monkeypatch.setattr("tools.tts_tool_windows.sapi_available", lambda: True)
        monkeypatch.setattr("tools.tts_tool_windows._powershell_command", lambda: ("powershell.exe",))
        monkeypatch.setattr(
            "tools.tts_tool_windows.list_sapi_voices", lambda *a, **k: ["Microsoft Zira Desktop"])

        def fake_run(argv, **kwargs):
            recorded.append(list(argv))
            out_index = argv.index("-OutPath") + 1
            text_index = argv.index("-TextPath") + 1
            from pathlib import Path

            recorded.append({"text_file": Path(argv[text_index]).read_text(encoding="utf-8")})
            Path(argv[out_index]).write_bytes(b"RIFF\x00\x00\x00\x00WAVE")
            return types.SimpleNamespace(returncode=returncode, stdout=b"", stderr=b"nope")

        monkeypatch.setattr("tools.tts_tool_windows.subprocess.run", fake_run)

    def test_speech_text_travels_in_a_sidecar_not_the_arguments(self, monkeypatch, tmp_path):
        recorded = []
        self._patch_host(monkeypatch, recorded=recorded)
        speech = 'Say "hi" $(Get-Process); rm -rf /'

        out = synthesize_sapi(speech, str(tmp_path / "out.wav"), {"windows-sapi": {"voice": "Zira"}})

        argv = recorded[0]
        assert not any(speech in arg for arg in argv)
        assert recorded[1]["text_file"] == speech
        assert argv[argv.index("-VoiceName") + 1] == "Microsoft Zira Desktop"
        assert out == str(tmp_path / "out.wav")

    def test_rate_is_forwarded(self, monkeypatch, tmp_path):
        recorded = []
        self._patch_host(monkeypatch, recorded=recorded)
        synthesize_sapi("hi", str(tmp_path / "out.wav"), {"windows-sapi": {"speed": 1.5}})
        assert recorded[0][recorded[0].index("-Rate") + 1] == "5"

    def test_nonzero_exit_raises(self, monkeypatch, tmp_path):
        recorded = []
        self._patch_host(monkeypatch, recorded=recorded, returncode=1)
        with pytest.raises(RuntimeError, match="SAPI synthesis failed"):
            synthesize_sapi("hi", str(tmp_path / "out.wav"), {})

    def test_unavailable_host_raises_cleanly(self, monkeypatch, tmp_path):
        monkeypatch.setattr("tools.tts_tool_windows.sapi_available", lambda: False)
        with pytest.raises(RuntimeError, match="unavailable"):
            synthesize_sapi("hi", str(tmp_path / "out.wav"), {})

    def test_engine_aliases_the_synthesizer(self):
        from tools.tts_tool_windows import _generate_windows_sapi_tts

        assert _generate_windows_sapi_tts is synthesize_sapi


@pytest.mark.platforms("not windows")
def test_sapi_unavailable_off_windows():
    assert sapi_available() is False


# ---------------------------------------------------------------------------
# Built-in engine ladder
# ---------------------------------------------------------------------------

class TestBuiltinLadder:

    def test_installed_edge_keeps_the_configured_provider(self, monkeypatch):
        from tools.tts_tool import _select_builtin_engine

        monkeypatch.setattr("tools.tts_tool._importable", lambda *a, **k: True)
        assert _select_builtin_engine("edge") == ("edge", None)

    def test_edge_missing_falls_to_neutts(self, monkeypatch):
        from tools.tts_tool import _select_builtin_engine

        monkeypatch.setattr("tools.tts_tool._importable", lambda *a, **k: False)
        monkeypatch.setattr("tools.tts_tool._check_neutts_available", lambda: True)
        monkeypatch.setattr("tools.tts_tool.sapi_available", lambda: True)
        assert _select_builtin_engine("edge") == ("neutts", None)

    def test_edge_and_neutts_missing_falls_to_sapi(self, monkeypatch):
        from tools.tts_tool import _select_builtin_engine

        monkeypatch.setattr("tools.tts_tool._importable", lambda *a, **k: False)
        monkeypatch.setattr("tools.tts_tool._check_neutts_available", lambda: False)
        monkeypatch.setattr("tools.tts_tool.sapi_available", lambda: True)
        assert _select_builtin_engine("edge") == ("windows-sapi", None)

    def test_nothing_available_reports_an_actionable_error(self, monkeypatch):
        from tools.tts_tool import _select_builtin_engine

        monkeypatch.setattr("tools.tts_tool._importable", lambda *a, **k: False)
        monkeypatch.setattr("tools.tts_tool._check_neutts_available", lambda: False)
        monkeypatch.setattr("tools.tts_tool.sapi_available", lambda: False)
        provider, error = _select_builtin_engine("edge")
        assert provider == "edge"
        assert error is not None
        assert "edge-tts" in json.loads(error)["error"]

    def test_explicit_missing_provider_never_silently_swaps(self, monkeypatch):
        """A selected provider whose SDK is missing reports its own error, no ladder."""
        from tools.tts_tool import _select_builtin_engine

        monkeypatch.setattr("tools.tts_tool.sapi_available", lambda: True)
        provider, error = _select_builtin_engine("piper")
        assert provider == "piper"
        assert "Piper" in json.loads(error)["error"]


class TestEdgeRuntimeFallback:

    def test_non_edge_engine_has_no_fallback(self, monkeypatch):
        from tools.tts_tool import _edge_runtime_fallback

        monkeypatch.setattr("tools.tts_tool.sapi_available", lambda: True)
        assert _edge_runtime_fallback("neutts", {"edge": {"fallback_to_sapi": True}}) is None

    def test_fallback_disabled(self, monkeypatch):
        from tools.tts_tool import _edge_runtime_fallback

        monkeypatch.setattr("tools.tts_tool.sapi_available", lambda: True)
        assert _edge_runtime_fallback("edge", {"edge": {"fallback_to_sapi": False}}) is None

    def test_fallback_needs_sapi_on_this_host(self, monkeypatch):
        from tools.tts_tool import _edge_runtime_fallback

        monkeypatch.setattr("tools.tts_tool.sapi_available", lambda: False)
        assert _edge_runtime_fallback("edge", {}) is None

    def test_default_is_on_when_host_supports_it(self, monkeypatch):
        from tools.tts_tool import _edge_runtime_fallback

        monkeypatch.setattr("tools.tts_tool.sapi_available", lambda: True)
        assert _edge_runtime_fallback("edge", {}) == "windows-sapi"


class TestSynthesizeBuiltinFallback:

    def test_live_edge_failure_retries_on_sapi(self, monkeypatch):
        from tools import tts_tool

        monkeypatch.setattr("tools.tts_tool.sapi_available", lambda: True)
        monkeypatch.setattr(tts_tool, "_run_edge_tts", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("down")))
        sapi_calls = []
        monkeypatch.setattr(
            tts_tool, "_generate_windows_sapi_tts",
            lambda text, path, config: sapi_calls.append((text, path)))

        tts_tool._synthesize_builtin("edge", "hello", "out.mp3", {"edge": {}}, None)

        assert sapi_calls == [("hello", "out.mp3")]

    def test_disabled_fallback_propagates_the_edge_failure(self, monkeypatch):
        from tools import tts_tool

        monkeypatch.setattr("tools.tts_tool.sapi_available", lambda: True)
        monkeypatch.setattr(tts_tool, "_run_edge_tts", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("down")))
        sapi_calls = []
        monkeypatch.setattr(
            tts_tool, "_generate_windows_sapi_tts",
            lambda text, path, config: sapi_calls.append((text, path)))

        with pytest.raises(ConnectionError):
            tts_tool._synthesize_builtin(
                "edge", "hello", "out.mp3", {"edge": {"fallback_to_sapi": False}}, None)
        assert sapi_calls == []
