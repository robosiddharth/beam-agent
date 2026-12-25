"""E2E audit tests for Voice Agent routes, BVIE pipeline, and Voice Pack Manager."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import pytest


def test_voice_live_status_route_registered():
    """GET /api/audio/voice-live/status must be registered on audio.router."""
    from beam_cli.web_routers import audio

    paths_and_methods = {
        (route.path, tuple(sorted(getattr(route, "methods", ()) or ())))
        for route in audio.router.routes
    }
    assert any(
        path == "/api/audio/voice-live/status" and "GET" in methods
        for path, methods in paths_and_methods
    ), "Missing @router.get('/api/audio/voice-live/status') on get_voice_live_status"


def test_bvie_clause_chunker_imports_cleanly():
    """tools.voice.bvie.tts.clause_chunker must import without NameError on Optional."""
    pytest.importorskip("numpy", reason="numpy optional dep not installed in test env")
    from tools.voice.bvie.tts.clause_chunker import ClauseChunker

    chunker = ClauseChunker()
    assert chunker is not None


def test_bvie_context_ledger_monotonic_clock_alignment():
    """SpokenWordContextLedger must work cleanly with monotonic timestamps from BargeInController."""
    import time

    pytest.importorskip("numpy", reason="numpy optional dep not installed in test env")
    from tools.voice.bvie.orchestrator.context_ledger import SpokenWordContextLedger

    ledger = SpokenWordContextLedger()
    t0_s = time.monotonic()
    ledger.record_word("Hello", est_playback_time=t0_s)
    ledger.record_word("world", est_playback_time=t0_s + 0.2)
    ledger.record_word("later", est_playback_time=t0_s + 2.0)

    spoken = ledger.on_barge_in(t0_s + 0.5)
    assert "Hello" in spoken and "world" in spoken and "later" not in spoken, (
        f"Unexpected barge-in truncation: spoken={spoken!r}"
    )


def test_voice_pack_incomplete_dir_rejected_by_apply_pack_selection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """apply_pack_selection must require complete pack (.voice-pack.json), not partial dir."""
    from tools import voice_pack_manager as vpm

    monkeypatch.setenv("BEAM_HOME", str(tmp_path))
    pack_id = vpm.PACK_OFFLINE_LIGHTWEIGHT
    manifest = vpm.VOICE_PACKS[pack_id]
    pack_dir = vpm.get_pack_dir(pack_id)
    pack_dir.mkdir(parents=True, exist_ok=True)
    # Create dummy entries without writing .voice-pack.json completion marker
    for entry in manifest.files:
        target = pack_dir / entry.dest
        if entry.kind == "directory":
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"partial")

    with pytest.raises(RuntimeError):
        vpm.apply_pack_selection(pack_id)


def test_transcribe_stream_ws_ignores_nondict_json():
    """transcribe-stream WS must not crash with AttributeError on non-dict JSON text frames."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from beam_cli.web_routers import audio

    class _FakeStreamingSession:
        def __init__(self):
            self.cancelled = False
            self.finalized = False

        def set_input_rate(self, rate: int) -> None:
            self.rate = rate

        def push_audio(self, data: bytes) -> None:
            pass

        def finalize(self) -> str:
            self.finalized = True
            return "hello world"

        def cancel(self) -> None:
            self.cancelled = True

    fake_session = _FakeStreamingSession()
    app = FastAPI()
    app.include_router(audio.router)
    client = TestClient(app)

    with patch("tools.transcription_streaming.open_streaming_session", return_value=fake_session):
        with client.websocket_connect("/api/audio/transcribe-stream") as ws:
            ws.send_text(json.dumps({"sample_rate": 16000}))
            # Non-dict JSON frames must be ignored cleanly rather than raising AttributeError
            ws.send_text(json.dumps(["not", "a", "dict"]))
            ws.send_text(json.dumps("string-payload"))
            ws.send_text(json.dumps({"eos": True}))
            msg = ws.receive_json()
            assert msg.get("type") == "final"
            assert msg.get("text") == "hello world"
            assert fake_session.finalized is True
            assert fake_session.cancelled is False
