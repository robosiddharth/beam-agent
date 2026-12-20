"""Tests for tools.voice_pack_manager: manifests, async download/resume/verify/delete.

All network is faked with httpx.MockTransport; BEAM_HOME is isolated.
"""

import asyncio
import hashlib

import httpx
import pytest

from tools.voice_pack_manager import (
    VOICE_PACKS,
    PACK_BEAM_PACK,
    PACK_OFFLINE_LIGHTWEIGHT,
    PACK_OFFLINE_STUDIO,
    PACK_ONLINE_FREE,
    _download_states,
    apply_pack_selection,
    delete_voice_pack,
    download_voice_pack,
    get_active_pack,
    get_download_status,
    get_installed_voice_packs,
    verify_pack_checksums,
)


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    home = tmp_path / "beam"
    home.mkdir()
    monkeypatch.setenv("BEAM_HOME", str(home))
    monkeypatch.setenv("BEAM_HOME_OVERRIDE", "")
    _download_states.clear()
    yield
    _download_states.clear()


def _tiny_manifest(monkeypatch):
    from tools.voice_pack_manager import PackFile, VoicePackManifest
    import tools.voice_pack_manager as vpm

    bodies = {
        "https://example.com/tiny/a.bin?download=true": b"hello world!",
        "https://example.com/tiny/b.bin?download=true": b"12345",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url not in bodies:
            return httpx.Response(404, content=b"nope")
        data = bodies[url]
        range_header = request.headers.get("range")
        if range_header:
            start = int(range_header.split("=", 1)[1].rstrip("-"))
            remaining = data[start:]
            return httpx.Response(206, content=remaining, headers={
                "Content-Length": str(len(remaining)),
                "Content-Range": f"bytes {start}-{len(data) - 1}/{len(data)}",
            })
        return httpx.Response(200, content=data, headers={"Content-Length": str(len(data))})

    monkeypatch.setattr(vpm, "_open_http_client",
                        lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    manifest = VoicePackManifest(
        pack_id="test-tiny",
        display_name="Test Tiny",
        description="test pack",
        target_ram="test",
        estimated_download_bytes=17,
        estimated_ram_bytes=17,
        files=(
            PackFile("tts", "tts/a.bin", "https://example.com/tiny/a.bin?download=true",
                     "kokoro", size_bytes=12),
            PackFile("vad", "vad/b.bin", "https://example.com/tiny/b.bin?download=true",
                     "vad", size_bytes=5),
        ),
    )
    monkeypatch.setitem(VOICE_PACKS, "test-tiny", manifest)
    monkeypatch.setattr(vpm, "RETRY_BASE_SECONDS", 0)
    return manifest


class TestManifests:

    def test_packs_match_the_documented_footprints(self):
        lightweight = VOICE_PACKS[PACK_OFFLINE_LIGHTWEIGHT]
        studio = VOICE_PACKS[PACK_OFFLINE_STUDIO]
        assert 330 * 1024 * 1024 <= lightweight.estimated_download_bytes <= 400 * 1024 * 1024
        assert 1200 * 1024 * 1024 <= studio.estimated_download_bytes <= 1600 * 1024 * 1024
        assert lightweight.estimated_ram_bytes <= 1024 ** 3
        assert 1400 * 1024 * 1024 <= studio.estimated_ram_bytes <= 2500 * 1024 * 1024

    def test_roles_and_public_hf_urls(self):
        for manifest in VOICE_PACKS.values():
            roles = {entry.role for entry in manifest.files}
            assert {"tts", "stt", "vad"} <= roles
            for entry in manifest.files:
                assert entry.url.startswith("https://huggingface.co/"), entry.url
                assert entry.dest and entry.engine_dir

    def test_beam_pack_manifest(self):
        beam = VOICE_PACKS[PACK_BEAM_PACK]
        assert beam.display_name == "Beam Pack"
        assert 330 * 1024 * 1024 <= beam.estimated_download_bytes <= 400 * 1024 * 1024
        assert beam.estimated_ram_bytes <= 1024 ** 3  # Under 1 GB
        assert "<1 GB" in beam.target_ram
        files = beam.files
        repos = {e.repo for e in files if e.repo}
        assert repos == {
            "csukuangfj/kokoro-int8-multi-lang-v1_0",
            "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09",
            "R4kSo1997/sherpa-onnx-silero-vad-v5",
        }
        engine_names = [e.engine_filename_or_dest for e in files]
        assert "kokoro-v1.0.onnx" in engine_names
        assert "model.int8.onnx" in engine_names
        assert "silero_vad.onnx" in engine_names

    def test_lightweight_uses_kokoro_sensevoice_silero(self):
        files = VOICE_PACKS[PACK_OFFLINE_LIGHTWEIGHT].files
        repos = {e.repo for e in files if e.repo}
        assert repos == {
            "csukuangfj/kokoro-int8-multi-lang-v1_0",
            "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09",
            "R4kSo1997/sherpa-onnx-silero-vad-v5",
        }
        engine_names = [e.engine_filename_or_dest for e in files]
        assert "kokoro-v1.0.onnx" in engine_names
        assert "model.int8.onnx" in engine_names
        assert "silero_vad.onnx" in engine_names

    def test_studio_uses_kokoro_fp32_whisper_turbo_silero(self):
        # Audio8 Realistic ships no sherpa ONNX (verified) — Studio is Kokoro v1.0 FP32.
        dests = [e.dest for e in VOICE_PACKS[PACK_OFFLINE_STUDIO].files]
        assert any("model.onnx" in d for d in dests)
        assert any("turbo-encoder" in d for d in dests)
        assert any("silero" in d for d in dests)
        repos = {e.repo for e in VOICE_PACKS[PACK_OFFLINE_STUDIO].files if e.repo}
        assert repos == {
            "csukuangfj/kokoro-multi-lang-v1_0",
            "csukuangfj/sherpa-onnx-whisper-turbo",
            "R4kSo1997/sherpa-onnx-silero-vad-v5",
        }

    def test_unknown_pack_is_rejected(self):
        assert verify_pack_checksums("nope") is False
        assert delete_voice_pack("nope") is False


class TestInstallStatus:

    def test_empty_home_reports_missing_packs(self):
        packs = get_installed_voice_packs()
        assert set(packs) == {PACK_BEAM_PACK, PACK_OFFLINE_LIGHTWEIGHT, PACK_OFFLINE_STUDIO}
        for row in packs.values():
            assert row["installed"] is False
            assert row["missing_files"]
            assert row["size_bytes"] == 0

    @pytest.mark.asyncio
    async def test_download_verify_delete_roundtrip(self, monkeypatch, tmp_path):
        _tiny_manifest(monkeypatch)
        events: list[dict] = []

        assert await download_voice_pack("test-tiny", events.append) is True
        assert get_installed_voice_packs()["test-tiny"]["installed"] is True
        assert verify_pack_checksums("test-tiny") is True
        assert get_download_status("test-tiny")["status"] == "complete"
        assert any(e["type"] == "audio:voice-pack-progress" for e in events)
        assert any(e["status"] == "complete" for e in events)

        # Engine cache mirrors exist (what the loaders probe).
        home = tmp_path / "beam"
        assert (home / "cache" / "models" / "kokoro" / "a.bin").read_bytes() == b"hello world!"
        assert hashlib.sha256(b"hello world!").hexdigest() in (
            home / "cache" / "voice_packs" / "test-tiny" / "tts" / "a.bin.sha256"
        ).read_text()

        assert delete_voice_pack("test-tiny") is True
        assert get_installed_voice_packs()["test-tiny"]["installed"] is False
        assert delete_voice_pack("test-tiny") is False

    @pytest.mark.asyncio
    async def test_resume_continues_from_partial(self, monkeypatch, tmp_path):
        _tiny_manifest(monkeypatch)
        pack_dir = tmp_path / "beam" / "cache" / "voice_packs" / "test-tiny"
        partial = pack_dir / "tts" / "a.bin.part"
        partial.parent.mkdir(parents=True)
        partial.write_bytes(b"hello")

        assert await download_voice_pack("test-tiny") is True
        assert (pack_dir / "tts" / "a.bin").read_bytes() == b"hello world!"
        assert verify_pack_checksums("test-tiny") is True

    @pytest.mark.asyncio
    async def test_corruption_fails_verification(self, monkeypatch, tmp_path):
        _tiny_manifest(monkeypatch)
        assert await download_voice_pack("test-tiny") is True
        target = tmp_path / "beam" / "cache" / "voice_packs" / "test-tiny" / "tts" / "a.bin"
        target.write_bytes(b"corrupted data")
        assert verify_pack_checksums("test-tiny") is False

    @pytest.mark.asyncio
    async def test_directory_entries_download_from_repo_tree(self, monkeypatch, tmp_path):
        """A ``kind="directory"`` entry (Kokoro espeak-ng-data) enumerates the HF tree."""
        import tools.voice_pack_manager as vpm
        from tools.voice_pack_manager import PackFile, VoicePackManifest

        tree = [
            {"path": "espeak-ng-data/lang/en.txt", "type": "file"},
            {"path": "espeak-ng-data/README", "type": "file"},
            {"path": "other.txt", "type": "file"},
        ]
        bodies = {
            "https://huggingface.co/test-org/test-repo/resolve/main/espeak-ng-data/lang/en.txt?download=true": b"en",
            "https://huggingface.co/test-org/test-repo/resolve/main/espeak-ng-data/README?download=true": b"readme",
        }

        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "tree/main" in url:
                return httpx.Response(200, content=json_bytes(tree),
                                      headers={"Content-Type": "application/json"})
            if url in bodies:
                return httpx.Response(200, content=bodies[url],
                                      headers={"Content-Length": str(len(bodies[url]))})
            return httpx.Response(404, content=b"nope")

        def json_bytes(obj) -> bytes:
            import json as _json

            return _json.dumps(obj).encode("utf-8")

        monkeypatch.setattr(vpm, "_open_http_client",
                            lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        monkeypatch.setattr(vpm, "RETRY_BASE_SECONDS", 0)
        manifest = VoicePackManifest(
            pack_id="test-dir", display_name="Test Dir", description="t", target_ram="t",
            estimated_download_bytes=6, estimated_ram_bytes=6,
            files=(PackFile("tts", "tts/espeak-ng-data",
                            "https://huggingface.co/test-org/test-repo/tree/main/espeak-ng-data",
                            "kokoro", kind="directory", repo="test-org/test-repo",
                            repo_dir="espeak-ng-data"),),
        )
        monkeypatch.setitem(VOICE_PACKS, "test-dir", manifest)

        assert await download_voice_pack("test-dir") is True
        base = tmp_path / "beam" / "cache" / "voice_packs" / "test-dir" / "tts" / "espeak-ng-data"
        assert (base / "lang" / "en.txt").read_bytes() == b"en"
        assert (base / "README").read_bytes() == b"readme"
        assert (tmp_path / "beam" / "cache" / "models" / "kokoro" / "lang" / "en.txt").is_file()


class TestSelection:

    def test_default_active_is_online_free(self):
        assert get_active_pack() == PACK_ONLINE_FREE

    def test_online_free_selection_writes_config(self, tmp_path):
        (tmp_path / "beam" / "config.yaml").write_text("voice:\n  active_pack: offline-lightweight\n")
        applied = apply_pack_selection(PACK_ONLINE_FREE)
        assert applied["voice.active_pack"] == PACK_ONLINE_FREE
        assert applied["voice.online_free"] is True
        assert applied["tts.provider"] == "edge"
        assert get_active_pack() == PACK_ONLINE_FREE

    def test_beam_pack_selection_requires_install(self):
        with pytest.raises(RuntimeError, match="not installed"):
            apply_pack_selection(PACK_BEAM_PACK)

    def test_offline_selection_requires_install(self):
        with pytest.raises(RuntimeError, match="not installed"):
            apply_pack_selection(PACK_OFFLINE_LIGHTWEIGHT)

    def test_unknown_pack_raises(self):
        with pytest.raises(ValueError, match="unknown voice pack"):
            apply_pack_selection("bogus")


class TestVoicePackSSRF:

    def test_open_http_client_installs_connect_and_redirect_guards(self):
        import tools.voice_pack_manager as vpm

        client = vpm._open_http_client()
        try:
            assert client._transport._beam_ssrf_guarded is True
            assert vpm._ssrf_redirect_guard in client.event_hooks["response"]
        finally:
            asyncio.run(client.aclose())

    @pytest.mark.parametrize("location", [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8080/voice.bin",
    ])
    def test_redirect_guard_blocks_internal_targets(self, location):
        import tools.voice_pack_manager as vpm

        req = httpx.Request("GET", "https://huggingface.co/model/file.bin")
        resp = httpx.Response(302, headers={"location": location}, request=req)
        with pytest.raises(ValueError, match="Blocked redirect to private/internal address"):
            asyncio.run(vpm._ssrf_redirect_guard(resp))
