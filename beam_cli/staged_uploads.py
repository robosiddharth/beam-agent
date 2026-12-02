"""Browser uploads staged in a profile home, and the receipt ``file.attach`` redeems."""

from __future__ import annotations

from contextlib import contextmanager, suppress
import os
from pathlib import Path
import re
import secrets
import stat
import time

from fastapi import HTTPException

import beam_constants
from beam_cli.install_identity import get_install_id
from beam_cli.web_deps import late

MAX_UPLOAD_BYTES = int(getattr(beam_constants, "WEBAPP_ATTACHMENT_MAX_BYTES", 50 * 1024 * 1024))
_is_current_profile = late("_is_current_profile", "beam_cli.web_server_profiles")
_resolve_profile_dir = late("_resolve_profile_dir", "beam_cli.web_server_profiles")
_UPLOADS_DIR = "uploads"
_STAGED_PREFIX = "web-"
_CHUNK_BYTES = 1024 * 1024
_UPLOAD_RETENTION_SECONDS = 7 * 24 * 60 * 60
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_filename(value: str | None) -> str:
    name = Path(str(value or "attachment"))
    stem = _SAFE_FILENAME_RE.sub("-", name.stem).strip(".-") or "attachment"
    suffix = _SAFE_FILENAME_RE.sub("-", name.suffix).rstrip(".-")[:119]
    return stem[:120 - len(suffix)] + suffix


def _prune_stale_uploads(root: Path, *, now: float | None = None) -> None:
    cutoff = (time.time() if now is None else now) - _UPLOAD_RETENTION_SECONDS
    try:
        entries = list(root.iterdir())
    except OSError:
        return
    for entry in entries:
        if not entry.name.startswith(_STAGED_PREFIX):
            continue
        try:
            metadata = entry.stat(follow_symlinks=False)
            if stat.S_ISREG(metadata.st_mode) and metadata.st_mtime < cutoff:
                entry.unlink()
        except OSError:
            continue


@contextmanager
def removed_on_failure(target: Path):
    try:
        yield
    except BaseException:
        with suppress(OSError):
            target.unlink(missing_ok=True)
        raise


def resolve_upload_home(profile: str | None) -> Path:
    from beam_constants import assert_named_profile_home_live, get_beam_home

    if _is_current_profile(profile):
        home = get_beam_home()
    else:
        home = _resolve_profile_dir(profile.strip())
    try:
        assert_named_profile_home_live(home)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Profile home is unavailable") from exc
    return home


def ensure_profile_subdir(
    home: Path,
    name: str,
    *,
    denied: str,
    failed: str,
    mode: int | None = None,
) -> Path:
    from beam_constants import mkdir_under_beam_home

    directory = home / name
    try:
        mkdir_under_beam_home(directory)
        if mode is not None:
            directory.chmod(mode)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Profile was deleted during upload") from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=denied) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"{failed}: {exc}") from exc
    return directory


def publish_staged_upload(staged, profile_home: Path, filename: str) -> Path:
    from beam_constants import assert_named_profile_home_live

    upload_root = ensure_profile_subdir(
        profile_home,
        _UPLOADS_DIR,
        denied="Upload directory is not writable",
        failed="Could not create upload directory",
        mode=0o700,
    )
    _prune_stale_uploads(upload_root)
    target = upload_root / f"{_STAGED_PREFIX}{secrets.token_hex(8)}-{_safe_filename(filename)}"
    try:
        with removed_on_failure(target):
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                staged.seek(0)
                while chunk := staged.read(_CHUNK_BYTES):
                    handle.write(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            assert_named_profile_home_live(profile_home)
        return target
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Profile was deleted during upload") from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Could not stage file: {exc}") from exc


def staged_upload_descriptor(path: Path, profile_home: Path) -> dict | None:
    install_id = get_install_id()
    if not install_id:
        return None
    return {
        "install_id": install_id,
        "path": str(path),
        "profile_home": str(profile_home),
    }


def parse_staged_upload(descriptor: object) -> tuple[str, str]:
    if not isinstance(descriptor, dict):
        raise ValueError("invalid staged upload")
    install_id = get_install_id()
    if not install_id or descriptor.get("install_id") != install_id:
        raise ValueError("Staged attachment belongs to another Beam backend; select the file again")
    raw_home = descriptor.get("profile_home")
    raw_path = descriptor.get("path")
    if not isinstance(raw_home, str) or not raw_home or not isinstance(raw_path, str) or not raw_path:
        raise ValueError("invalid staged upload source")
    return raw_home, raw_path


def resolve_staged_upload(home: Path, raw_path: str) -> Path:
    from beam_constants import assert_named_profile_home_live

    assert_named_profile_home_live(home)
    source = Path(raw_path)
    if source.is_symlink():
        raise ValueError("staged upload is no longer a regular file")
    source = source.resolve(strict=True)
    if (
        source.parent != (home / _UPLOADS_DIR).resolve(strict=True)
        or not source.name.startswith(_STAGED_PREFIX)
        or not source.is_file()
    ):
        raise ValueError("staged upload is outside its source profile")
    if source.stat().st_size > MAX_UPLOAD_BYTES:
        raise ValueError("staged upload exceeds the browser attachment size limit")
    return source


def is_staged_upload(home: Path, target: Path) -> bool:
    try:
        uploads = (home / _UPLOADS_DIR).resolve(strict=True)
    except (OSError, RuntimeError):
        return False
    return target.parent == uploads and target.name.startswith(_STAGED_PREFIX) and target.is_file()
