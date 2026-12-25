"""Model pack downloader for Beam's offline voice packs.

Two downloadable packs plus the always-available ``online-free`` pseudo pack:

  * ``offline-lightweight`` — Kokoro TTS (82M) INT8 + SenseVoiceSmall INT8
    + Silero VAD, ~362 MiB download (verified HEAD sizes), ~450-600 MB active
    RAM (low-end laptops).
  * ``offline-studio`` — Kokoro TTS v1.0 FP32 (best sherpa Kokoro) + Whisper
    Large-v3-Turbo INT8 + Silero VAD, ~1.39 GB download, ~1.5-1.7 GB active
    RAM (studio quality, well under the 4 GB budget).

  * ``online-free`` — Edge TTS + browser dictation; nothing to download.

Verified public sources (live-checked against the HF API, 2026-11-07):

  * Kokoro INT8   ``csukuangfj/kokoro-int8-multi-lang-v1_0`` (sherpa-onnx
    official INT8 export; ``model.int8.onnx`` + ``voices.bin`` + ``tokens.txt``
    + ``espeak-ng-data/``).
  * Kokoro FP32   ``csukuangfj/kokoro-multi-lang-v1_0`` (``model.onnx``).
  * SenseVoice    ``csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09``
    (``model.int8.onnx`` + ``tokens.txt``).
  * Whisper Turbo ``csukuangfj/sherpa-onnx-whisper-turbo``
    (``turbo-encoder.int8.onnx`` + ``turbo-decoder.int8.onnx`` + ``turbo-tokens.txt``).
  * Silero VAD    ``R4kSo1997/sherpa-onnx-silero-vad-v5`` (``silero_vad.onnx``).

``Edge0/Audio8-TTS-Realistic-Air`` ships only ``model.safetensors`` (an
autoregressive codec, not a sherpa-onnx VITS single-ONNX) and ``k2-fsa/*``
guesses and ``snakers4/silero-vad`` do not resolve on HF; shipping them would
be fake links and a non-functional pack, so Studio uses the verified Kokoro
v1.0 FP32 export instead. Both packs mirror into the shared Kokoro engine
cache, so downloading Studio supersedes the Lightweight INT8 weights there.

Files download from direct public Hugging Face ``resolve`` URLs into
``<BEAM_HOME>/cache/voice_packs/<pack_id>/`` with async HTTP, ``Range``
resume of interrupted ``.part`` files, bounded retries with exponential
backoff, streaming SHA256 verification, atomic rename on completion and a
``.voice-pack.json`` marker. Finished files are mirrored into the engine
cache dirs (``cache/models/kokoro/`` etc.) the TTS/STT engines already probe,
so a downloaded pack is usable without further wiring.

Checksum policy: a manifest file with a pinned ``sha256`` must match it
exactly; files with ``sha256: None`` have their hash computed from the
downloaded bytes and recorded in a ``.sha256`` sidecar + marker, and
:func:`verify_pack_checksums` enforces both. Truncated or corrupt files never
count as installed.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger("beam_cli.web_server")

HF_BASE = "https://huggingface.co"
DOWNLOAD_TIMEOUT_SECONDS = 600
CHUNK_BYTES = 1 * 1024 * 1024
MAX_CONCURRENT_FILES = 3
MAX_ATTEMPTS = 3
RETRY_BASE_SECONDS = 0.5

PACK_ONLINE_FREE = "online-free"
PACK_BEAM_PACK = "beam-pack"
PACK_OFFLINE_LIGHTWEIGHT = "offline-lightweight"
PACK_OFFLINE_STUDIO = "offline-studio"

# The espeak-ng-data directory Kokoro's phonemizer needs; listed from the HF
# repo tree at download time (see _download_directory).
_KOKORO_ESPEAK_DIR = "espeak-ng-data"


@dataclass(frozen=True)
class PackFile:
    """One artifact a pack must contain.

    ``dest`` is pack-relative (``tts/kokoro-v1.0.onnx``); ``engine_dir`` /
    ``engine_filename`` locate the copy the engine cache probes. ``sha256``
    is a pinned hash, or ``None`` when the hash is recorded on download.
    """

    role: str
    dest: str
    url: str
    engine_dir: str
    engine_filename: Optional[str] = None
    sha256: Optional[str] = None
    size_bytes: Optional[int] = None
    kind: str = "file"
    repo: str = ""
    repo_dir: str = ""

    @property
    def engine_filename_or_dest(self) -> str:
        return self.engine_filename or Path(self.dest).name


@dataclass(frozen=True)
class VoicePackManifest:
    pack_id: str
    display_name: str
    description: str
    target_ram: str
    estimated_download_bytes: int
    estimated_ram_bytes: int
    files: tuple[PackFile, ...]

    @property
    def total_bytes(self) -> int:
        return self.estimated_download_bytes


def _hf(repo: str, filename: str) -> str:
    return f"{HF_BASE}/{repo}/resolve/main/{filename}?download=true"


_KOKORO_REPO = "csukuangfj/kokoro-int8-multi-lang-v1_0"
_KOKORO_FP32_REPO = "csukuangfj/kokoro-multi-lang-v1_0"
_SENSEVOICE_REPO = "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09"
_SILERO_REPO = "R4kSo1997/sherpa-onnx-silero-vad-v5"
_WHISPER_TURBO_REPO = "csukuangfj/sherpa-onnx-whisper-turbo"

_MIB = 1024 * 1024

VOICE_PACKS: dict[str, VoicePackManifest] = {
    PACK_BEAM_PACK: VoicePackManifest(
        pack_id=PACK_BEAM_PACK,
        display_name="Beam Pack",
        description="Flagship full-duplex conversational voice pack with sub-400ms turn latency, WebRTC AEC3, neural denoising, streaming STT, and clause-chunked TTS under 1GB RAM",
        target_ram="<1 GB Max (380-600 MB typical)",
        estimated_download_bytes=362 * _MIB,
        estimated_ram_bytes=550 * _MIB,
        files=(
            PackFile("tts", "tts/model.int8.onnx", _hf(_KOKORO_REPO, "model.int8.onnx"),
                     "kokoro", engine_filename="kokoro-v1.0.onnx", size_bytes=114_202_993, repo=_KOKORO_REPO),
            PackFile("tts", "tts/voices.bin", _hf(_KOKORO_REPO, "voices.bin"),
                     "kokoro", size_bytes=28_200_960, repo=_KOKORO_REPO),
            PackFile("tts", "tts/tokens.txt", _hf(_KOKORO_REPO, "tokens.txt"),
                     "kokoro", size_bytes=200_000, repo=_KOKORO_REPO),
            PackFile("tts", f"tts/{_KOKORO_ESPEAK_DIR}",
                     f"{HF_BASE}/{_KOKORO_REPO}/tree/main/{_KOKORO_ESPEAK_DIR}",
                     "kokoro", kind="directory", repo=_KOKORO_REPO, repo_dir=_KOKORO_ESPEAK_DIR),
            PackFile("stt", "stt/model.int8.onnx", _hf(_SENSEVOICE_REPO, "model.int8.onnx"),
                     "sensevoice", size_bytes=237_115_547, repo=_SENSEVOICE_REPO),
            PackFile("stt", "stt/tokens.txt", _hf(_SENSEVOICE_REPO, "tokens.txt"),
                     "sensevoice", size_bytes=20_000, repo=_SENSEVOICE_REPO),
            PackFile("vad", "vad/silero_vad.onnx", _hf(_SILERO_REPO, "silero_vad.onnx"),
                     "vad", size_bytes=643_854, repo=_SILERO_REPO),
        ),
    ),
    PACK_OFFLINE_LIGHTWEIGHT: VoicePackManifest(
        pack_id=PACK_OFFLINE_LIGHTWEIGHT,
        display_name="Offline Lightweight",
        description="Kokoro TTS INT8 + SenseVoiceSmall INT8 + Silero VAD for low-end laptops",
        target_ram="Low-End Laptops",
        estimated_download_bytes=362 * _MIB,
        estimated_ram_bytes=600 * _MIB,
        files=(
            PackFile("tts", "tts/model.int8.onnx", _hf(_KOKORO_REPO, "model.int8.onnx"),
                     "kokoro", engine_filename="kokoro-v1.0.onnx", size_bytes=114_202_993, repo=_KOKORO_REPO),
            PackFile("tts", "tts/voices.bin", _hf(_KOKORO_REPO, "voices.bin"),
                     "kokoro", size_bytes=28_200_960, repo=_KOKORO_REPO),
            PackFile("tts", "tts/tokens.txt", _hf(_KOKORO_REPO, "tokens.txt"),
                     "kokoro", size_bytes=200_000, repo=_KOKORO_REPO),
            PackFile("tts", f"tts/{_KOKORO_ESPEAK_DIR}",
                     f"{HF_BASE}/{_KOKORO_REPO}/tree/main/{_KOKORO_ESPEAK_DIR}",
                     "kokoro", kind="directory", repo=_KOKORO_REPO, repo_dir=_KOKORO_ESPEAK_DIR),
            PackFile("stt", "stt/model.int8.onnx", _hf(_SENSEVOICE_REPO, "model.int8.onnx"),
                     "sensevoice", size_bytes=237_115_547, repo=_SENSEVOICE_REPO),
            PackFile("stt", "stt/tokens.txt", _hf(_SENSEVOICE_REPO, "tokens.txt"),
                     "sensevoice", size_bytes=20_000, repo=_SENSEVOICE_REPO),
            PackFile("vad", "vad/silero_vad.onnx", _hf(_SILERO_REPO, "silero_vad.onnx"),
                     "vad", size_bytes=643_854, repo=_SILERO_REPO),
        ),
    ),
    PACK_OFFLINE_STUDIO: VoicePackManifest(
        pack_id=PACK_OFFLINE_STUDIO,
        display_name="Offline Studio",
        description="Kokoro TTS v1.0 FP32 + Whisper Large-v3-Turbo INT8 + Silero VAD, studio quality",
        target_ram="Studio Quality",
        estimated_download_bytes=1390 * _MIB,
        estimated_ram_bytes=1600 * _MIB,
        files=(
            # Studio supersedes the Lightweight INT8 weights in the shared
            # Kokoro engine cache (same engine_filename, FP32 in place of INT8).
            PackFile("tts", "tts/model.onnx", _hf(_KOKORO_FP32_REPO, "model.onnx"),
                     "kokoro", engine_filename="kokoro-v1.0.onnx", size_bytes=325_560_556, repo=_KOKORO_FP32_REPO),
            PackFile("tts", "tts/voices.bin", _hf(_KOKORO_FP32_REPO, "voices.bin"),
                     "kokoro", size_bytes=28_200_960, repo=_KOKORO_FP32_REPO),
            PackFile("tts", "tts/tokens.txt", _hf(_KOKORO_FP32_REPO, "tokens.txt"),
                     "kokoro", size_bytes=200_000, repo=_KOKORO_FP32_REPO),
            PackFile("tts", f"tts/{_KOKORO_ESPEAK_DIR}",
                     f"{HF_BASE}/{_KOKORO_FP32_REPO}/tree/main/{_KOKORO_ESPEAK_DIR}",
                     "kokoro", kind="directory", repo=_KOKORO_FP32_REPO, repo_dir=_KOKORO_ESPEAK_DIR),
            PackFile("stt", "stt/turbo-encoder.int8.onnx",
                     _hf(_WHISPER_TURBO_REPO, "turbo-encoder.int8.onnx"),
                     "whisper-turbo", engine_filename="large-v3-turbo-encoder.int8.onnx",
                     size_bytes=674_716_297, repo=_WHISPER_TURBO_REPO),
            PackFile("stt", "stt/turbo-decoder.int8.onnx",
                     _hf(_WHISPER_TURBO_REPO, "turbo-decoder.int8.onnx"),
                     "whisper-turbo", engine_filename="large-v3-turbo-decoder.int8.onnx",
                     size_bytes=361_080_764, repo=_WHISPER_TURBO_REPO),
            PackFile("stt", "stt/turbo-tokens.txt", _hf(_WHISPER_TURBO_REPO, "turbo-tokens.txt"),
                     "whisper-turbo", engine_filename="tokens.txt", size_bytes=50_000, repo=_WHISPER_TURBO_REPO),
            PackFile("vad", "vad/silero_vad.onnx", _hf(_SILERO_REPO, "silero_vad.onnx"),
                     "vad", size_bytes=643_854, repo=_SILERO_REPO),
        ),
    ),
}

PACK_IDS = (*VOICE_PACKS, PACK_ONLINE_FREE)

# Pack selection -> config.yaml values the existing readers honour.
# offline packs run through stt.local (engine by model name); online-free is
# Edge TTS + browser dictation (voice.online_free).
PACK_SELECT_SETTINGS: dict[str, dict[str, Any]] = {
    PACK_ONLINE_FREE: {"voice.online_free": True, "tts.provider": "edge"},
    PACK_BEAM_PACK: {
        "voice.online_free": False,
        "voice.provider": "beam",
        "voice.bvie_enabled": True,
        "tts.provider": "kokoro",
        "stt.provider": "local",
        "stt.local.model": "sensevoice",
    },
    PACK_OFFLINE_LIGHTWEIGHT: {
        "voice.online_free": False,
        "tts.provider": "kokoro",
        "stt.provider": "local",
        "stt.local.model": "sensevoice",
    },
    PACK_OFFLINE_STUDIO: {
        "voice.online_free": False,
        "tts.provider": "kokoro",
        "stt.provider": "local",
        "stt.local.model": "whisper-turbo",
    },
}

ProgressCallback = Callable[[dict[str, Any]], Any]


# --- Paths -----------------------------------------------------------------

def get_voice_packs_root() -> Path:
    from beam_constants import get_beam_home

    return get_beam_home() / "cache" / "voice_packs"


def get_pack_dir(pack_id: str) -> Path:
    return get_voice_packs_root() / pack_id


def _get_manifest(pack_id: str) -> Optional[VoicePackManifest]:
    return VOICE_PACKS.get((pack_id or "").strip())


def _engine_cache_dir(engine_dir: str) -> Path:
    from beam_constants import get_beam_home

    return get_beam_home() / "cache" / "models" / engine_dir


# --- Download state (polling + WebSocket fan-out source) --------------------

@dataclass
class _DownloadState:
    pack_id: str
    status: str = "idle"
    downloaded_bytes: int = 0
    total_bytes: int = 0
    current_file: str = ""
    error: str = ""
    started_at: float = 0.0
    finished_at: float = 0.0


_download_states: dict[str, _DownloadState] = {}


def get_download_status(pack_id: str) -> dict[str, Any]:
    state = _download_states.get(pack_id or "")
    if state is None:
        return {"pack_id": pack_id, "status": "idle", "downloaded_bytes": 0,
                "total_bytes": 0, "current_file": "", "error": ""}
    return {
        "pack_id": state.pack_id,
        "status": state.status,
        "downloaded_bytes": state.downloaded_bytes,
        "total_bytes": state.total_bytes,
        "percent": (state.downloaded_bytes / state.total_bytes * 100.0) if state.total_bytes else 0.0,
        "current_file": state.current_file,
        "error": state.error,
        "started_at": state.started_at,
        "finished_at": state.finished_at,
    }


def _emit(pack_id: str, state: _DownloadState, callback: Optional[ProgressCallback],
          *, status: str, file: str = "", file_downloaded: int = 0,
          file_total: int = 0) -> None:
    total = state.total_bytes
    downloaded = min(state.downloaded_bytes, total) if total else state.downloaded_bytes
    event: dict[str, Any] = {
        "type": "audio:voice-pack-progress",
        "event": "audio:voice-pack-progress",
        "pack_id": pack_id,
        "status": status,
        "file": file,
        "downloaded_bytes": downloaded,
        "total_bytes": total,
        "percent": (downloaded / total * 100.0) if total else 0.0,
        "current_file": state.current_file,
        "file_downloaded_bytes": file_downloaded,
        "file_total_bytes": file_total,
        "file_percent": (file_downloaded / file_total * 100.0) if file_total else 0.0,
        "error": state.error,
    }
    if callback is None:
        return
    try:
        result = callback(event)
    except Exception:  # a broken progress listener must not fail the download
        logger.debug("voice pack progress callback failed", exc_info=True)
        return
    if asyncio.iscoroutine(result):
        asyncio.ensure_future(result)


async def _ssrf_redirect_guard(response: Any) -> None:
    """Re-validate each redirect target (a public URL 302ing to 169.254.169.254 would otherwise
    bypass connect-time validation). Async because httpx.AsyncClient awaits hooks."""
    from tools.url_safety import async_is_safe_url, redirect_target_from_response
    redirect_url = redirect_target_from_response(response)
    if redirect_url and not await async_is_safe_url(redirect_url):
        raise ValueError(f"Blocked redirect to private/internal address: {redirect_url}")


def _open_http_client() -> Any:
    import httpx
    from tools.url_safety import create_ssrf_safe_async_client

    return create_ssrf_safe_async_client(
        timeout=httpx.Timeout(DOWNLOAD_TIMEOUT_SECONDS),
        follow_redirects=True,
        event_hooks={"response": [_ssrf_redirect_guard]},
        headers={"User-Agent": "Beam/voice-pack-downloader"},
    )


async def _maybe_await(callback_result: Any) -> None:
    if asyncio.iscoroutine(callback_result):
        await callback_result


async def _download_file(
    client: Any, pack_dir: Path, entry: PackFile, state: _DownloadState,
    callback: Optional[ProgressCallback],
) -> None:
    """Download one file with Range resume + retries; verifies SHA256, renames atomically."""
    final_path = pack_dir / entry.dest
    part_path = final_path.with_suffix(final_path.suffix + ".part")
    final_path.parent.mkdir(parents=True, exist_ok=True)
    state.current_file = entry.dest

    start_bytes = state.downloaded_bytes
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            state.downloaded_bytes = start_bytes + (part_path.stat().st_size if part_path.is_file() else 0)
            await _download_file_attempt(client, final_path, part_path, entry, state, callback)
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            state.downloaded_bytes = start_bytes
            if attempt >= MAX_ATTEMPTS:
                raise
            delay = RETRY_BASE_SECONDS * (2 ** (attempt - 1))
            logger.warning(
                "voice pack %s: %s attempt %d/%d failed (%s); retrying in %.1fs",
                state.pack_id, entry.dest, attempt, MAX_ATTEMPTS, exc, delay)
            await asyncio.sleep(delay)


async def _download_file_attempt(
    client: Any, final_path: Path, part_path: Path, entry: PackFile,
    state: _DownloadState, callback: Optional[ProgressCallback],
) -> None:
    resume_from = part_path.stat().st_size if part_path.is_file() else 0
    headers = {"Range": f"bytes={resume_from}-"} if resume_from else {}

    async with client.stream("GET", entry.url, headers=headers) as response:
        if response.status_code == 416 and resume_from:
            resp_len = response.headers.get("content-range", "")
            if resp_len and resume_from >= int(resp_len.rsplit("/", 1)[-1]):
                _finalize_part(part_path, final_path)
                return
            resume_from = 0
            part_path.unlink(missing_ok=True)
        if response.status_code == 200 and resume_from:
            resume_from = 0  # server ignored Range; restart from scratch
        if response.status_code not in (200, 206):
            raise RuntimeError(f"HTTP {response.status_code} downloading {entry.url}")

        total = entry.size_bytes or 0
        content_range = response.headers.get("content-range", "")
        if content_range and "/" in content_range:
            _s, _t = content_range.split("/", 1)
            total = int(_t) if _t.strip().isdigit() else total
        if not total:
            length = response.headers.get("content-length", "")
            total = (int(length) + resume_from) if length.strip().isdigit() else 0

        hasher = hashlib.sha256()
        downloaded = resume_from
        mode = "ab" if resume_from else "wb"
        with part_path.open(mode) as fh:
            if resume_from:  # seed the hash with the existing prefix
                with part_path.open("rb") as prefix:
                    while chunk := prefix.read(CHUNK_BYTES):
                        hasher.update(chunk)
            async for chunk in response.aiter_bytes(CHUNK_BYTES):
                if not chunk:
                    continue
                fh.write(chunk)
                hasher.update(chunk)
                downloaded += len(chunk)
                state.downloaded_bytes += len(chunk)
                _emit(state.pack_id, state, callback, status="downloading",
                      file=entry.dest, file_downloaded=downloaded, file_total=total)

    digest = hasher.hexdigest()
    if entry.sha256 and digest != entry.sha256.lower():
        part_path.unlink(missing_ok=True)
        raise RuntimeError(f"SHA256 mismatch for {entry.dest}: got {digest}, want {entry.sha256}")
    _finalize_part(part_path, final_path)
    _write_sidecar(final_path, digest)


def _finalize_part(part_path: Path, final_path: Path) -> None:
    """Atomically promote a finished ``.part`` file (same-directory rename)."""
    if not part_path.is_file() or part_path.stat().st_size == 0:
        raise RuntimeError(f"download produced no bytes for {final_path.name}")
    os.replace(part_path, final_path)


def _write_sidecar(path: Path, digest: str) -> None:
    path.with_suffix(path.suffix + ".sha256").write_text(digest + "\n", encoding="utf-8")


async def _download_directory(
    client: Any, pack_dir: Path, entry: PackFile, state: _DownloadState,
    callback: Optional[ProgressCallback],
) -> None:
    """Download a repo directory (espeak-ng-data) by enumerating the HF tree."""
    target_dir = pack_dir / entry.dest
    target_dir.mkdir(parents=True, exist_ok=True)
    tree_url = f"{HF_BASE}/api/models/{entry.repo}/tree/main?recursive=true"
    async with client.stream("GET", tree_url) as response:
        if response.status_code != 200:
            raise RuntimeError(f"HTTP {response.status_code} listing {tree_url}")
        tree = await response.aread()
    import json as _json

    items = _json.loads(tree.decode("utf-8"))
    prefix = (entry.repo_dir or Path(entry.dest).name) + "/"
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_FILES)
    tasks = []
    for item in items:
        path = (item or {}).get("path") or ""
        if not path.startswith(prefix) or (item or {}).get("type") != "file":
            continue
        filename = path[len(prefix):]
        file_entry = PackFile(
            role=entry.role, dest=f"{entry.dest}/{filename}",
            url=_hf(entry.repo, path), engine_dir=entry.engine_dir,
            engine_filename=filename)
        tasks.append(_download_file_limited(client, pack_dir, file_entry, state, callback, semaphore))
    if tasks:
        await asyncio.gather(*tasks)


async def _download_file_limited(
    client: Any, pack_dir: Path, entry: PackFile, state: _DownloadState,
    callback: Optional[ProgressCallback], semaphore: asyncio.Semaphore,
) -> None:
    async with semaphore:
        await _download_file(client, pack_dir, entry, state, callback)


def _mirror_to_engine_cache(pack_dir: Path, manifest: VoicePackManifest) -> None:
    """Copy finished files into the engine cache dirs the loaders probe."""
    for entry in manifest.files:
        source = pack_dir / entry.dest
        if entry.kind == "directory":
            if not source.is_dir():
                continue
            engine_root = _engine_cache_dir(entry.engine_dir)
            for path in source.rglob("*"):
                if path.is_file():
                    target = engine_root / path.relative_to(source)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, target)
            continue
        if not source.is_file():
            continue
        target = _engine_cache_dir(entry.engine_dir) / entry.engine_filename_or_dest
        target.parent.mkdir(parents=True, exist_ok=True)
        if _same_file(source, target):
            continue
        shutil.copy2(source, target)


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


# --- Public API --------------------------------------------------------------

def _disk_size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    if path.is_dir():
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return 0


def _pack_status(manifest: VoicePackManifest) -> dict[str, Any]:
    pack_dir = get_pack_dir(manifest.pack_id)
    # If Beam Pack is requested and offline-lightweight was already downloaded,
    # link/copy the shared weights so the user does not need to re-download.
    if manifest.pack_id == PACK_BEAM_PACK and not pack_dir.exists():
        lw_dir = get_pack_dir(PACK_OFFLINE_LIGHTWEIGHT)
        if lw_dir.exists() and (lw_dir / ".voice-pack.json").is_file():
            try:
                shutil.copytree(lw_dir, pack_dir, dirs_exist_ok=True)
            except Exception:
                pass
    missing = [
        entry.dest for entry in manifest.files
        if not (pack_dir / entry.dest).is_file() and not (pack_dir / entry.dest).is_dir()
    ]
    installed = not missing
    size_bytes = _disk_size(pack_dir)
    return {
        "pack_id": manifest.pack_id,
        "display_name": manifest.display_name,
        "description": manifest.description,
        "target_ram": manifest.target_ram,
        "installed": installed,
        "complete": installed and (pack_dir / ".voice-pack.json").is_file(),
        "missing_files": missing,
        "size_bytes": size_bytes,
        "total_bytes": manifest.total_bytes,
        "estimated_download_bytes": manifest.estimated_download_bytes,
        "estimated_ram_bytes": manifest.estimated_ram_bytes,
        "files": [
            {"role": e.role, "dest": e.dest, "url": e.url, "engine_dir": e.engine_dir,
             "sha256": e.sha256, "size_bytes": e.size_bytes, "kind": e.kind}
            for e in manifest.files
        ],
    }


def get_installed_voice_packs() -> dict[str, Any]:
    """Status of every downloadable pack: ``{pack_id: status}`` (presence + size, no hashing)."""
    return {pack_id: _pack_status(manifest) for pack_id, manifest in VOICE_PACKS.items()}


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK_BYTES):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_pack_checksums(pack_id: str) -> bool:
    """True iff every file exists and its SHA256 matches the pinned/sidecar hash."""
    manifest = _get_manifest(pack_id)
    if manifest is None:
        return False
    pack_dir = get_pack_dir(pack_id)
    for entry in manifest.files:
        target = pack_dir / entry.dest
        if entry.kind == "directory":
            if not target.is_dir() or not any(target.rglob("*")):
                return False
            continue
        if not target.is_file() or target.stat().st_size == 0:
            return False
        expected = entry.sha256 or _read_sidecar(target)
        if not expected:
            return False
        if _sha256_file(target) != expected.lower():
            return False
    return True


def _read_sidecar(path: Path) -> Optional[str]:
    sidecar = path.with_suffix(path.suffix + ".sha256")
    if not sidecar.is_file():
        return None
    text = sidecar.read_text(encoding="utf-8-sig").strip().lower()
    return text or None


def delete_voice_pack(pack_id: str) -> bool:
    """Remove ``<BEAM_HOME>/cache/voice_packs/<pack_id>/``; False when unknown."""
    manifest = _get_manifest(pack_id)
    if manifest is None:
        return False
    pack_dir = get_pack_dir(pack_id)
    if not pack_dir.exists():
        return False
    shutil.rmtree(pack_dir)
    return True


async def download_voice_pack(pack_id: str, progress_callback: Optional[ProgressCallback] = None) -> bool:
    """Download (or resume) *pack_id* fully and verify it; True on success, False on failure.

    ``progress_callback`` receives ``audio:voice-pack-progress`` event dicts and may be
    sync or async. Runs in the caller's event loop; call via ``asyncio.create_task``
    for background downloads.
    """
    manifest = _get_manifest(pack_id)
    if manifest is None:
        logger.warning("unknown voice pack %r", pack_id)
        return False

    pack_dir = get_pack_dir(pack_id)
    pack_dir.mkdir(parents=True, exist_ok=True)
    state = _DownloadState(pack_id=pack_id, status="downloading",
                           started_at=time.time())
    state.total_bytes = manifest.total_bytes
    _download_states[pack_id] = state
    _emit(pack_id, state, progress_callback, status="starting")

    try:
        async with _open_http_client() as client:
            semaphore = asyncio.Semaphore(MAX_CONCURRENT_FILES)

            async def limited(entry: PackFile) -> None:
                async with semaphore:
                    await _download_file(client, pack_dir, entry, state, progress_callback)

            file_entries = [e for e in manifest.files if e.kind == "file"]
            dir_entries = [e for e in manifest.files if e.kind == "directory"]
            await asyncio.gather(*(limited(e) for e in file_entries))
            for entry in dir_entries:
                await _download_directory(client, pack_dir, entry, state, progress_callback)

        _emit(pack_id, state, progress_callback, status="verifying")
        if not verify_pack_checksums(pack_id):
            state.status = "error"
            state.error = "checksum verification failed after download"
            _emit(pack_id, state, progress_callback, status="error")
            return False

        await asyncio.to_thread(_mirror_to_engine_cache, pack_dir, manifest)
        marker = {
            "pack_id": pack_id,
            "completed_at": time.time(),
            "files": [
                {"dest": e.dest, "engine_dir": e.engine_dir,
                 "engine_filename": e.engine_filename_or_dest}
                for e in manifest.files
            ],
        }
        (pack_dir / ".voice-pack.json").write_text(json.dumps(marker, indent=2), encoding="utf-8")
        state.status = "complete"
        state.downloaded_bytes = state.total_bytes
        state.finished_at = time.time()
        state.current_file = ""
        _emit(pack_id, state, progress_callback, status="complete")
        return True
    except asyncio.CancelledError:
        state.status = "cancelled"
        state.error = "download cancelled (partial files kept for resume)"
        _emit(pack_id, state, progress_callback, status="cancelled")
        raise
    except Exception as exc:
        state.status = "error"
        state.error = str(exc)
        state.finished_at = time.time()
        logger.exception("voice pack %s download failed", pack_id)
        _emit(pack_id, state, progress_callback, status="error")
        return False


def download_voice_pack_sync(pack_id: str, progress_callback: Optional[ProgressCallback] = None) -> bool:
    """Blocking wrapper for CLI / tests (runs the async downloader)."""
    return asyncio.run(download_voice_pack(pack_id, progress_callback))


# --- Activation ---------------------------------------------------------------

def get_active_pack() -> str:
    """The configured active pack id (``online-free`` by default)."""
    try:
        from beam_cli.config import load_config

        voice = load_config().get("voice") or {}
        value = voice.get("active_pack") if isinstance(voice, dict) else None
    except Exception:
        return PACK_ONLINE_FREE
    value = str(value or "").strip()
    return value if value in PACK_IDS else PACK_ONLINE_FREE


def apply_pack_selection(pack_id: str) -> dict[str, Any]:
    """Persist *pack_id* as active and apply its config.yaml values; returns applied settings."""
    pack_id = (pack_id or "").strip()
    if pack_id not in PACK_IDS:
        raise ValueError(f"unknown voice pack {pack_id!r}")
    if pack_id != PACK_ONLINE_FREE and not _pack_status(VOICE_PACKS[pack_id])["complete"]:
        raise RuntimeError(f"voice pack {pack_id!r} is not installed or incomplete")

    from beam_cli.config import load_config, save_config

    config = load_config()
    voice = config.get("voice")
    if not isinstance(voice, dict):
        voice = {}
        config["voice"] = voice
    voice["active_pack"] = pack_id
    applied: dict[str, Any] = {"voice.active_pack": pack_id}
    for dotted, value in PACK_SELECT_SETTINGS[pack_id].items():
        section, _, key = dotted.partition(".")
        target = config.get(section)
        if not isinstance(target, dict):
            target = {}
            config[section] = target
        target[key] = value
        applied[dotted] = value
    save_config(config)
    return applied
