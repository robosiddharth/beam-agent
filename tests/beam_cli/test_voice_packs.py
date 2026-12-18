"""Router tests for the voice-pack endpoints in beam_cli.web_routers.audio."""

import asyncio

import pytest
from fastapi import HTTPException

from beam_cli.web_models import VoicePackDownloadRequest, VoicePackSelectRequest


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    home = tmp_path / "beam"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    yield


@pytest.mark.asyncio
async def test_list_reports_all_packs_and_active(monkeypatch):
    from beam_cli.web_routers import audio
    from tools.voice_pack_manager import PACK_BEAM_PACK, PACK_OFFLINE_LIGHTWEIGHT, PACK_ONLINE_FREE

    monkeypatch.setattr("tools.voice_pack_manager.get_active_pack", lambda: PACK_OFFLINE_LIGHTWEIGHT)
    result = await audio.get_voice_packs()
    assert result["ok"] is True
    assert result["active_pack"] == PACK_OFFLINE_LIGHTWEIGHT
    by_id = {row["pack_id"]: row for row in result["packs"]}
    assert set(by_id) == {PACK_BEAM_PACK, PACK_OFFLINE_LIGHTWEIGHT, "offline-studio", PACK_ONLINE_FREE}
    assert by_id[PACK_OFFLINE_LIGHTWEIGHT]["active"] is True
    assert by_id[PACK_ONLINE_FREE]["installed"] is True
    assert by_id[PACK_ONLINE_FREE]["size_bytes"] == 0
    assert by_id["offline-studio"]["installed"] is False
    assert by_id["offline-studio"]["missing_files"]


@pytest.mark.asyncio
async def test_download_starts_background_task_and_broadcasts(monkeypatch):
    from beam_cli.web_routers import audio

    calls: list[str] = []

    async def fake_download(pack_id, callback=None):
        calls.append(pack_id)
        if callback is not None:
            await callback({"type": "audio:voice-pack-progress", "pack_id": pack_id,
                            "status": "downloading", "percent": 10.0})
        return True

    monkeypatch.setattr("tools.voice_pack_manager.download_voice_pack", fake_download)
    broadcasts: list[tuple] = []

    async def fake_broadcast(event):
        broadcasts.append(event["pack_id"])

    monkeypatch.setattr(audio, "_broadcast_voice_pack_progress", fake_broadcast)

    result = await audio.download_voice_pack_endpoint(
        VoicePackDownloadRequest(pack_id="offline-lightweight"))
    assert result == {"ok": True, "pack_id": "offline-lightweight", "status": "downloading",
                      "progress": result["progress"]}
    assert calls == []
    task = audio._voice_pack_tasks["offline-lightweight"]
    assert await task is True
    assert calls == ["offline-lightweight"]
    await asyncio.sleep(0)
    assert broadcasts == ["offline-lightweight"]


@pytest.mark.asyncio
async def test_download_unknown_pack_is_404():
    from beam_cli.web_routers import audio

    with pytest.raises(HTTPException) as excinfo:
        await audio.download_voice_pack_endpoint(VoicePackDownloadRequest(pack_id="bogus"))
    assert excinfo.value.status_code == 404


@pytest.mark.asyncio
async def test_select_online_free_activates_and_applies():
    from beam_cli.web_routers import audio

    result = await audio.select_voice_pack_endpoint(VoicePackSelectRequest(pack_id="online-free"))
    assert result["ok"] is True
    assert result["active_pack"] == "online-free"
    assert result["applied"]["voice.online_free"] is True
    assert result["applied"]["tts.provider"] == "edge"


@pytest.mark.asyncio
async def test_cancel_without_running_task_is_idle():
    from beam_cli.web_routers import audio

    result = await audio.cancel_voice_pack_endpoint(VoicePackDownloadRequest(pack_id="offline-studio"))
    assert result == {"ok": True, "pack_id": "offline-studio", "status": "idle"}


@pytest.mark.asyncio
async def test_select_unknown_pack_is_404():
    from beam_cli.web_routers import audio

    with pytest.raises(HTTPException) as excinfo:
        await audio.select_voice_pack_endpoint(VoicePackSelectRequest(pack_id="bogus"))
    assert excinfo.value.status_code == 404


@pytest.mark.asyncio
async def test_select_missing_offline_pack_is_409():
    from beam_cli.web_routers import audio

    with pytest.raises(HTTPException) as excinfo:
        await audio.select_voice_pack_endpoint(VoicePackSelectRequest(pack_id="offline-studio"))
    assert excinfo.value.status_code == 409
