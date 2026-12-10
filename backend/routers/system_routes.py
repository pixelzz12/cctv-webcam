from __future__ import annotations

import asyncio
import os
import platform
import time

import psutil
from fastapi import APIRouter, Depends, HTTPException

from backend.auth import require_auth
from backend.camera.supervisor import camera_supervisor
from backend.config import settings
from backend.database import db, now_display
from backend.integrations.n8n_notifier import n8n_notifier
from backend.integrations.presence import presence_armer
from backend.recording.recorder import recorder
from backend.recording.retention import get_storage_stats, run_retention_cleanup
from backend.recording.timelapse import timelapse_manager
from backend.vision.pipeline import vision_pipeline

router = APIRouter(prefix="/api/system", tags=["system"])
_START_TIME = time.monotonic()


@router.get("/status")
async def system_status(user=Depends(require_auth)):
    """Lightweight status endpoint for NOVA Dashboard, Proxmox Monitor HUD, and System page."""
    storage = await get_storage_stats()
    events_today = await db.count_events_today()
    proc = psutil.Process(os.getpid())
    mem_mb = round(proc.memory_info().rss / (1024 * 1024), 1)
    cpu_pct = round(psutil.cpu_percent(interval=None), 1)
    cam = camera_supervisor.get_status()
    vis = vision_pipeline.get_telemetry()
    rec = recorder.get_status()

    return {
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "ONLINE",
        "uptime_sec": int(time.monotonic() - _START_TIME),
        "server_time": now_display(),
        "platform": platform.system(),
        "mode": vis["mode"],
        "camera_state": cam["state"],
        "camera_connected": cam["state"] == "LIVE",
        "camera_name": cam["active_name"],
        "door_state": vis["door_state"],
        "door_calibrated": vis["door_calibrated"],
        "light_state": vis["light_state"],
        "mean_luma": vis["mean_luma"],
        "ai_backend": vis["ai_backend"],
        "yolo_ready": vis["ai_backend"] == "YOLOv8n_ONNX_CPU",
        "recording": rec["recording"],
        "vaapi": rec["vaapi"],
        "ffmpeg": rec["ffmpeg"],
        "cpu_percent": cpu_pct,
        "ram_mb": mem_mb,
        "storage": storage,
        "storage_used_gb": storage["used_gb"],
        "events_today": events_today,
        "presence": presence_armer.get_status(),
        "timelapse_frames": timelapse_manager.frame_count(),
        "n8n_status": n8n_notifier.last_status,
        "n8n_error": n8n_notifier.last_error,
    }


@router.get("/events")
async def list_events(limit: int = 30, user=Depends(require_auth)):
    return {"events": await db.list_events(limit=min(limit, 200))}


@router.get("/audit-logs")
async def list_audit_logs(limit: int = 50, user=Depends(require_auth)):
    return {"logs": await db.list_audit_logs(limit=min(limit, 200))}


@router.post("/test-alert")
async def test_telegram_alert(user=Depends(require_auth)):
    frame = camera_supervisor.get_latest_frame()
    res = await n8n_notifier.send_alert(
        "TEST_ALERT",
        "NOVA Sentinel manual test alert from System & Security console",
        door_state=vision_pipeline.door_state,
        mode=vision_pipeline.mode,
        frame=frame,
        force=True,
    )
    return res


@router.post("/flush-clips")
async def flush_old_clips(days: int | None = None, user=Depends(require_auth)):
    result = await run_retention_cleanup(force_older_than_days=days)
    result["storage"] = await get_storage_stats()
    return result


@router.post("/download-yolo")
async def download_yolo_model(user=Depends(require_auth)):
    ok, msg = await asyncio.to_thread(vision_pipeline.person_detector.download_yolov8n_sync)
    if not ok:
        raise HTTPException(status_code=502, detail=f"Failed to download YOLOv8n ONNX: {msg}")
    return {"status": "ok", "message": msg, "ai_backend": vision_pipeline.person_detector.backend_name}
