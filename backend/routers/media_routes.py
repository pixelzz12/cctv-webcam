from __future__ import annotations

import asyncio
import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from backend.auth import require_auth
from backend.config import settings
from backend.database import db
from backend.recording.retention import delete_clip_files, get_storage_stats
from backend.recording.timelapse import timelapse_manager
from backend.ws_hub import ws_hub

router = APIRouter(prefix="/api/media", tags=["media"])


def _resolve_clip_path(clip: dict) -> Path:
    if clip.get("media_type") == "snapshot":
        return settings.SNAPSHOTS_DIR / clip["filename"]
    return settings.RECORDINGS_DIR / clip["filename"]


@router.get("/clips")
async def list_clips(
    trigger: str | None = None,
    date: str | None = None,
    limit: int = 100,
    user=Depends(require_auth),
):
    clips = await db.list_clips(trigger_filter=trigger, date_prefix=date, limit=min(limit, 300))
    storage = await get_storage_stats()
    return {"clips": clips, "storage": storage}


@router.get("/thumb/{clip_id}")
async def get_thumb(clip_id: int, user=Depends(require_auth)):
    clip = await db.get_clip(clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    tname = clip.get("thumb_path") or ""
    tpath = settings.THUMBS_DIR / tname if tname else None
    if tpath and tpath.exists():
        return FileResponse(str(tpath), media_type="image/jpeg")
    if clip.get("media_type") == "snapshot":
        spath = _resolve_clip_path(clip)
        if spath.exists():
            return FileResponse(str(spath), media_type="image/jpeg")
    raise HTTPException(status_code=404, detail="Thumbnail not found")


@router.get("/file/{clip_id}")
async def stream_media_file(
    clip_id: int,
    request: Request,
    download: bool = False,
    user=Depends(require_auth),
):
    """Authenticated media streaming with HTTP Range support for mobile/desktop video seek."""
    clip = await db.get_clip(clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Media not found")
    fpath = _resolve_clip_path(clip)
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="Media file missing on disk")

    media_type = "image/jpeg" if clip.get("media_type") == "snapshot" else "video/mp4"
    file_size = os.path.getsize(fpath)

    if download or media_type == "image/jpeg":
        headers = {}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{clip["filename"]}"'
        return FileResponse(str(fpath), media_type=media_type, headers=headers)

    range_header = request.headers.get("range")
    if not range_header:
        return FileResponse(
            str(fpath),
            media_type=media_type,
            headers={"Accept-Ranges": "bytes"},
        )

    # Parse "bytes=start-end"
    try:
        units, rng = range_header.split("=", 1)
        if units.strip() != "bytes":
            raise ValueError("Unsupported range unit")
        start_s, end_s = rng.split("-", 1)
        start = int(start_s) if start_s else 0
        end = int(end_s) if end_s else file_size - 1
        end = min(end, file_size - 1)
        if start > end or start >= file_size:
            raise HTTPException(status_code=416, detail="Range Not Satisfiable")
    except HTTPException:
        raise
    except Exception:
        start, end = 0, file_size - 1

    chunk_len = (end - start) + 1

    def file_iterator(path: Path, offset: int, length: int):
        with open(path, "rb") as f:
            f.seek(offset)
            remaining = length
            while remaining > 0:
                data = f.read(min(65536, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    return StreamingResponse(
        file_iterator(fpath, start, chunk_len),
        status_code=206,
        media_type=media_type,
        headers={
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(chunk_len),
        },
    )


@router.delete("/clips/{clip_id}")
async def delete_clip(clip_id: int, user=Depends(require_auth)):
    clip = await db.delete_clip(clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    delete_clip_files(clip)
    return {"deleted": clip_id, "storage": await get_storage_stats()}


@router.post("/timelapse/build")
async def build_timelapse_now(user=Depends(require_auth)):
    meta = await asyncio.to_thread(timelapse_manager.build_timelapse_sync)
    if not meta:
        raise HTTPException(
            status_code=409,
            detail=f"Need at least 2 captured timelapse frames (currently {timelapse_manager.frame_count()})",
        )
    clip = await db.add_clip(
        filename=meta["filename"],
        thumb_path=meta["thumb_path"],
        media_type=meta["media_type"],
        trigger_type="TIMELAPSE",
        duration_sec=meta["duration_sec"],
        size_bytes=meta["size_bytes"],
    )
    evt = await db.add_event("TIMELAPSE_BUILT", f"Daily timelapse generated ({meta['frames']} frames)", clip_id=clip["id"])
    await ws_hub.broadcast({"type": "event", "event": evt})
    return {"clip": clip, "frames": meta["frames"]}
