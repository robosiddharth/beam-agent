"""Authenticated browser-to-host attachment staging for Beam Desktop."""

from __future__ import annotations

import asyncio
import os

from fastapi import APIRouter, File, HTTPException, UploadFile

from beam_cli.staged_uploads import (
    MAX_UPLOAD_BYTES,
    publish_staged_upload,
    resolve_upload_home,
    staged_upload_descriptor,
)

router = APIRouter()


@router.post("/api/chat/file-upload")
async def upload_chat_file(
    file: UploadFile = File(...),
    profile: str | None = None,
):
    profile_home = await asyncio.to_thread(resolve_upload_home, profile)
    try:
        total = await asyncio.to_thread(file.file.seek, 0, os.SEEK_END)
        if total > MAX_UPLOAD_BYTES:
            cap_mib = MAX_UPLOAD_BYTES // (1024 * 1024)
            raise HTTPException(
                status_code=413,
                detail=f"File is too large; cap is {cap_mib} MiB",
            )
        target = await asyncio.to_thread(
            publish_staged_upload,
            file.file,
            profile_home,
            file.filename or "attachment",
        )
    finally:
        await file.close()

    result = {"ok": True, "path": str(target), "size": total}
    if descriptor := await asyncio.to_thread(staged_upload_descriptor, target, profile_home):
        result["staged_upload"] = descriptor
    return result
