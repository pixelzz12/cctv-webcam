from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.auth import require_auth
from backend.camera.supervisor import camera_supervisor
from backend.database import db
from backend.vision.pipeline import vision_pipeline
from backend.ws_hub import ws_hub

router = APIRouter(prefix="/api/zones", tags=["zones"])


class ZoneConfigRequest(BaseModel):
    roi_box: dict[str, Any] | None = None
    door_box: dict[str, Any] | None = None
    tripwire: dict[str, Any] | None = None
    motion_sensitivity: float | None = None
    ai_confidence: float | None = None
    door_threshold: float | None = None
    alert_cooldown_sec: int | None = None
    resolution: str | None = None
    fps: int | None = None
    n8n_webhook_url: str | None = None
    max_storage_gb: float | None = None
    retention_days: int | None = None
    notify_on_login: bool | None = None
    light_tracking_enabled: bool | None = None
    presence_enabled: bool | None = None
    presence_ip: str | None = None
    presence_away_min: int | None = None
    timelapse_enabled: bool | None = None
    timelapse_interval_sec: int | None = None


@router.get("/config")
async def get_zone_config(user=Depends(require_auth)):
    all_cfg = await db.get_all_settings()
    all_cfg["door_calibrated"] = vision_pipeline.door_detector.calibrated
    return all_cfg


@router.post("/config")
async def update_zone_config(body: ZoneConfigRequest, user=Depends(require_auth)):
    updates = body.model_dump(exclude_none=True)
    for k, v in updates.items():
        await db.set_setting(k, v)

    vision_pipeline.update_config(updates)

    cam_kwargs: dict[str, Any] = {}
    if "resolution" in updates:
        cam_kwargs["resolution"] = updates["resolution"]
    if "fps" in updates:
        cam_kwargs["fps"] = updates["fps"]
    if cam_kwargs:
        camera_supervisor.configure(**cam_kwargs)

    return {"status": "ok", "updated": list(updates.keys())}


@router.post("/door-baseline")
async def set_door_closed_baseline(user=Depends(require_auth)):
    if camera_supervisor.state != "LIVE":
        raise HTTPException(status_code=409, detail="Camera must be LIVE to calibrate door baseline")
    frame = camera_supervisor.get_latest_frame()
    if frame is None:
        raise HTTPException(status_code=409, detail="No live frame available")
    ok = vision_pipeline.calibrate_door(frame)
    if not ok:
        raise HTTPException(status_code=500, detail="Failed to capture door baseline")
    evt = await db.add_event("DOOR_CALIBRATED", "Door CLOSED baseline calibrated")
    await ws_hub.broadcast({"type": "event", "event": evt})
    return {"status": "ok", "door_state": vision_pipeline.door_state, "calibrated": True}
