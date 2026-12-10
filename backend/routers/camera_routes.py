from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend.auth import get_client_ip, require_auth
from backend.camera.supervisor import camera_supervisor
from backend.database import db
from backend.recording.recorder import recorder
from backend.vision.pipeline import vision_pipeline
from backend.ws_hub import ws_hub

router = APIRouter(tags=["camera"])


class CameraSelectRequest(BaseModel):
    device: str | None = None
    name: str | None = None
    auto_connect: bool | None = None


class CameraPowerRequest(BaseModel):
    enabled: bool


class ModeRequest(BaseModel):
    mode: str  # ARMED | DISARMED


class NightBoostRequest(BaseModel):
    mode: str  # off | on | auto


class MirrorRequest(BaseModel):
    enabled: bool


class RtspCameraRequest(BaseModel):
    name: str
    url: str


class RtspDeleteRequest(BaseModel):
    url: str


@router.get("/api/cameras")
async def list_cameras(refresh: bool = False, user=Depends(require_auth)) -> dict[str, Any]:
    if refresh:
        await asyncio.to_thread(camera_supervisor.refresh_devices_now)
    status = camera_supervisor.get_status()
    status["vision"] = vision_pipeline.get_telemetry()
    status["recorder"] = recorder.get_status()
    return status


@router.post("/api/cameras/select")
async def select_camera(body: CameraSelectRequest, user=Depends(require_auth)):
    if body.auto_connect is not None:
        await db.set_setting("auto_connect", body.auto_connect)
        camera_supervisor.configure(auto_connect=body.auto_connect)
    if body.device is not None:
        await db.set_setting("preferred_device", body.device)
        if body.name:
            await db.set_setting("preferred_camera", body.name)
        camera_supervisor.configure(
            preferred_device=body.device,
            preferred_camera=body.name or "",
        )
    return camera_supervisor.get_status()


@router.post("/api/cameras/power")
async def set_camera_power(body: CameraPowerRequest, request: Request, user=Depends(require_auth)):
    await db.set_setting("camera_enabled", body.enabled)
    if not body.enabled and recorder.is_recording:
        await asyncio.to_thread(recorder.stop_recording)
    camera_supervisor.configure(camera_enabled=body.enabled)
    ip = get_client_ip(request)
    ua = request.headers.get("user-agent", "")
    action_str = "CAMERA_POWER_ON" if body.enabled else "CAMERA_PRIVACY_OFF"
    await db.add_audit_log(action_str, ip, ua, f"Camera hardware {'enabled' if body.enabled else 'released'}")
    evt = await db.add_event(
        action_str,
        "Camera powered ON" if body.enabled else "Camera OFF (Hard Privacy Release)",
    )
    await ws_hub.broadcast({"type": "event", "event": evt})
    return camera_supervisor.get_status()


@router.post("/api/cameras/mode")
async def set_mode(body: ModeRequest, request: Request, user=Depends(require_auth)):
    mode = body.mode.upper()
    if mode not in ("ARMED", "DISARMED"):
        raise HTTPException(status_code=400, detail="Mode must be ARMED or DISARMED")
    await db.set_setting("mode", mode)
    vision_pipeline.update_config({"mode": mode})
    evt = await db.add_event("MODE_CHANGED", f"System mode set to {mode}")
    await ws_hub.broadcast({"type": "event", "event": evt})
    return {"mode": mode}


@router.post("/api/cameras/night-boost")
async def set_night_boost(body: NightBoostRequest, user=Depends(require_auth)):
    nb = body.mode.lower()
    if nb not in ("off", "on", "auto"):
        raise HTTPException(status_code=400, detail="night-boost must be off, on, or auto")
    await db.set_setting("night_boost", nb)
    camera_supervisor.configure(night_boost=nb)
    return {"night_boost": nb}


@router.post("/api/cameras/mirror")
async def set_mirror(body: MirrorRequest, user=Depends(require_auth)):
    await db.set_setting("mirror", body.enabled)
    camera_supervisor.configure(mirror=body.enabled)
    return {"mirror": body.enabled}


@router.get("/api/cameras/rtsp")
async def list_rtsp_cameras(user=Depends(require_auth)):
    cams = await db.get_setting("rtsp_cameras", [])
    return {"rtsp_cameras": cams if isinstance(cams, list) else []}


@router.post("/api/cameras/rtsp")
async def add_rtsp_camera(body: RtspCameraRequest, user=Depends(require_auth)):
    url = body.url.strip()
    name = body.name.strip() or "IP Camera"
    if not url.lower().startswith(("rtsp://", "http://", "https://")):
        raise HTTPException(status_code=400, detail="URL must start with rtsp://, http://, or https://")
    cams = await db.get_setting("rtsp_cameras", [])
    if not isinstance(cams, list):
        cams = []
    cams = [c for c in cams if c.get("url") != url]
    cams.append({"name": name, "url": url})
    await db.set_setting("rtsp_cameras", cams)
    camera_supervisor.configure(rtsp_cameras=cams)
    await asyncio.to_thread(camera_supervisor.refresh_devices_now)
    return {"rtsp_cameras": cams, "status": camera_supervisor.get_status()}


@router.delete("/api/cameras/rtsp")
async def remove_rtsp_camera(body: RtspDeleteRequest, user=Depends(require_auth)):
    cams = await db.get_setting("rtsp_cameras", [])
    if not isinstance(cams, list):
        cams = []
    cams = [c for c in cams if c.get("url") != body.url.strip()]
    await db.set_setting("rtsp_cameras", cams)
    camera_supervisor.configure(rtsp_cameras=cams)
    await asyncio.to_thread(camera_supervisor.refresh_devices_now)
    return {"rtsp_cameras": cams, "status": camera_supervisor.get_status()}


@router.post("/api/cameras/record/start")
async def start_manual_record(user=Depends(require_auth)):
    if camera_supervisor.state != "LIVE":
        raise HTTPException(status_code=409, detail="Camera is not LIVE")
    frame = camera_supervisor.get_latest_frame()
    ok = recorder.start_recording(
        trigger_type="MANUAL",
        manual=True,
        fps=camera_supervisor.target_fps,
        thumb_frame=frame,
    )
    if not ok:
        raise HTTPException(status_code=500, detail="Failed to start FFmpeg recorder")
    evt = await db.add_event("MANUAL_RECORD", "Manual recording started")
    await ws_hub.broadcast({"type": "event", "event": evt})
    return recorder.get_status()


@router.post("/api/cameras/record/stop")
async def stop_manual_record(user=Depends(require_auth)):
    meta = await asyncio.to_thread(recorder.stop_recording)
    return {"recorder": recorder.get_status(), "clip": meta}


@router.post("/api/cameras/snapshot")
async def take_snapshot(user=Depends(require_auth)):
    frame = camera_supervisor.get_latest_frame()
    if frame is None:
        raise HTTPException(status_code=409, detail="No frame available yet")
    meta = await asyncio.to_thread(recorder.save_snapshot, frame, "SNAPSHOT")
    clip = await db.add_clip(
        filename=meta["filename"],
        thumb_path=meta["thumb_path"],
        media_type="snapshot",
        trigger_type="SNAPSHOT",
        duration_sec=0.0,
        size_bytes=meta["size_bytes"],
    )
    evt = await db.add_event(
        "SNAPSHOT",
        "Manual HD snapshot captured",
        clip_id=clip["id"],
        snapshot_path=meta["filename"],
    )
    await ws_hub.broadcast({"type": "event", "event": evt})
    return {
        "clip": clip,
        "url": f"/api/media/file/{clip['id']}",
        "thumb_url": f"/api/media/thumb/{clip['id']}",
    }


@router.get("/api/stream/mjpeg")
async def stream_mjpeg(request: Request, user=Depends(require_auth)):
    ip = get_client_ip(request)
    ua = request.headers.get("user-agent", "")
    await db.add_audit_log("STREAM_OPEN", ip, ua, "Authenticated MJPEG live stream opened")

    async def frame_generator():
        last_seq = -1
        while True:
            if await request.is_disconnected():
                break
            jpeg, seq = await asyncio.to_thread(camera_supervisor.wait_for_jpeg, last_seq, 1.5)
            if jpeg is not None and seq != last_seq:
                last_seq = seq
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    b"Cache-Control: no-store\r\n\r\n"
                    + jpeg
                    + b"\r\n"
                )
            else:
                await asyncio.sleep(0.05)

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
