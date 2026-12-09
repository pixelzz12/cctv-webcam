from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backend.config import settings
from backend.database import db

logger = logging.getLogger("nova.recording.retention")
WIB = timezone(timedelta(hours=settings.TIMEZONE_OFFSET_HOURS))


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for p in path.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def delete_clip_files(clip: dict[str, Any]) -> None:
    fname = clip.get("filename", "")
    mtype = clip.get("media_type", "video")
    tname = clip.get("thumb_path", "")

    if fname:
        target = (settings.SNAPSHOTS_DIR / fname) if mtype == "snapshot" else (settings.RECORDINGS_DIR / fname)
        if target.exists():
            try:
                target.unlink()
            except OSError:
                pass
    if tname:
        thumb = settings.THUMBS_DIR / tname
        if thumb.exists():
            try:
                thumb.unlink()
            except OSError:
                pass


async def get_storage_stats() -> dict[str, Any]:
    used_bytes = _dir_size_bytes(settings.RECORDINGS_DIR)
    max_gb = float(await db.get_setting("max_storage_gb", settings.MAX_STORAGE_GB))
    retention_days = int(await db.get_setting("retention_days", settings.RETENTION_DAYS))
    used_gb = round(used_bytes / (1024 ** 3), 3)
    pct = round(min(100.0, (used_gb / max(max_gb, 0.1)) * 100.0), 1)
    return {
        "used_bytes": used_bytes,
        "used_gb": used_gb,
        "max_gb": max_gb,
        "retention_days": retention_days,
        "percent": pct,
    }


async def run_retention_cleanup(force_older_than_days: int | None = None) -> dict[str, int]:
    """Delete clips older than retention_days or exceeding max_storage_gb."""
    max_gb = float(await db.get_setting("max_storage_gb", settings.MAX_STORAGE_GB))
    ret_days = (
        force_older_than_days
        if force_older_than_days is not None
        else int(await db.get_setting("retention_days", settings.RETENTION_DAYS))
    )
    cutoff = datetime.now(WIB) - timedelta(days=max(0, ret_days))
    max_bytes = int(max_gb * (1024 ** 3))

    deleted = 0
    freed_bytes = 0

    clips = await db.list_oldest_clips()
    # 1. Age-based pruning
    for clip in clips:
        try:
            created = datetime.fromisoformat(clip["created_at"])
        except Exception:
            continue
        if created < cutoff:
            delete_clip_files(clip)
            await db.delete_clip(clip["id"])
            deleted += 1
            freed_bytes += int(clip.get("size_bytes", 0))

    # 2. Quota-based pruning
    used = _dir_size_bytes(settings.RECORDINGS_DIR)
    if used > max_bytes:
        remaining = await db.list_oldest_clips()
        for clip in remaining:
            if used <= max_bytes:
                break
            delete_clip_files(clip)
            await db.delete_clip(clip["id"])
            sz = int(clip.get("size_bytes", 0))
            used = max(0, used - sz)
            deleted += 1
            freed_bytes += sz

    if deleted:
        logger.info("Retention cleanup removed %d items (%.2f MB freed)", deleted, freed_bytes / (1024 * 1024))
    return {"deleted": deleted, "freed_bytes": freed_bytes}


async def retention_worker_loop() -> None:
    while True:
        try:
            await run_retention_cleanup()
        except Exception as exc:
            logger.warning("Retention worker error: %s", exc)
        await asyncio.sleep(900)  # every 15 minutes
