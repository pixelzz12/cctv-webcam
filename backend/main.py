from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.auth import ensure_admin_password_initialized, require_ws_auth
from backend.camera.supervisor import camera_supervisor
from backend.config import settings
from backend.database import db, now_display
from backend.integrations.n8n_notifier import n8n_notifier
from backend.integrations.presence import presence_armer
from backend.recording.recorder import recorder
from backend.recording.retention import retention_worker_loop
from backend.recording.timelapse import timelapse_manager
from backend.routers import (
    auth_routes,
    camera_routes,
    media_routes,
    sensor_routes,
    system_routes,
    zone_routes,
)
from backend.vision.pipeline import vision_pipeline
from backend.ws_hub import ws_hub

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("nova.main")


async def _telemetry_broadcast_loop() -> None:
    while True:
        try:
            payload = {
                "type": "telemetry",
                "server_time": now_display(),
                "camera": camera_supervisor.get_status(),
                "vision": vision_pipeline.get_telemetry(),
                "recorder": recorder.get_status(),
            }
            await ws_hub.broadcast(payload)
        except Exception as exc:
            logger.debug("Telemetry broadcast error: %s", exc)
        await asyncio.sleep(0.5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    await db.connect()
    await ensure_admin_password_initialized()

    # Load persisted settings into runtime modules
    saved = await db.get_all_settings()
    camera_supervisor.configure(
        camera_enabled=bool(saved.get("camera_enabled", True)),
        auto_connect=bool(saved.get("auto_connect", True)),
        preferred_camera=str(saved.get("preferred_camera", "")),
        preferred_device=str(saved.get("preferred_device", "")),
        resolution=str(saved.get("resolution", settings.DEFAULT_RESOLUTION)),
        fps=int(saved.get("fps", settings.DEFAULT_FPS)),
        night_boost=str(saved.get("night_boost", "auto")),
        mirror=bool(saved.get("mirror", False)),
        rtsp_cameras=saved.get("rtsp_cameras", []) if isinstance(saved.get("rtsp_cameras"), list) else [],
    )
    vision_pipeline.update_config(saved)

    loop = asyncio.get_running_loop()

    def _schedule(coro) -> None:
        try:
            asyncio.run_coroutine_threadsafe(coro, loop)
        except Exception:
            pass

    # Wire camera supervisor state changes -> clean recorder stop + event + WS
    def _on_camera_state_change(old_state: str, new_state: str, detail: str) -> None:
        if new_state in ("DISCONNECTED", "PRIVACY_OFF", "ERROR") and recorder.is_recording:
            recorder.stop_recording()
        if new_state == "LIVE":
            async def _emit_conn():
                evt = await db.add_event("CAMERA_CONNECTED", detail or "USB camera connected")
                await ws_hub.broadcast({"type": "event", "event": evt})
            _schedule(_emit_conn())
        elif old_state == "LIVE" and new_state == "DISCONNECTED":
            async def _emit_disc():
                evt = await db.add_event("CAMERA_DISCONNECTED", detail or "USB camera disconnected")
                await ws_hub.broadcast({"type": "event", "event": evt})
            _schedule(_emit_disc())

    # Wire vision pipeline events -> DB + auto-record + n8n alert + WS
    def _on_vision_event(
        event_type: str,
        label: str,
        confidence: float | None,
        direction: str | None,
        frame: np.ndarray | None,
    ) -> None:
        # Trigger event-based recording when ARMED
        if vision_pipeline.mode == "ARMED" and event_type in ("PERSON_DETECTED", "PERSON_ENTERED", "DOOR_OPENED"):
            trig = "PERSON" if "PERSON" in event_type else "DOOR"
            recorder.start_recording(
                trigger_type=trig,
                manual=False,
                fps=camera_supervisor.target_fps,
                thumb_frame=frame,
            )

        async def _persist_and_notify():
            evt = await db.add_event(
                event_type,
                label,
                confidence=confidence,
                direction=direction,
            )
            await ws_hub.broadcast({"type": "event", "event": evt})
            if vision_pipeline.mode == "ARMED" and event_type in (
                "PERSON_DETECTED",
                "PERSON_ENTERED",
                "PERSON_EXITED",
                "DOOR_OPENED",
                "FLASHLIGHT_ALERT",
                "LIGHT_ON",
                "LIGHT_OFF",
            ):
                await n8n_notifier.send_alert(
                    event_type,
                    label,
                    confidence=confidence,
                    direction=direction,
                    door_state=vision_pipeline.door_state,
                    mode=vision_pipeline.mode,
                    frame=frame,
                )

        _schedule(_persist_and_notify())

    # Wire recorder clip finalized -> DB + WS
    def _on_clip_saved(meta: dict[str, Any]) -> None:
        async def _save_clip():
            clip = await db.add_clip(
                filename=meta["filename"],
                thumb_path=meta["thumb_path"],
                media_type=meta["media_type"],
                trigger_type=meta["trigger_type"],
                duration_sec=meta["duration_sec"],
                size_bytes=meta["size_bytes"],
            )
            await ws_hub.broadcast({"type": "clip_saved", "clip": clip})
        _schedule(_save_clip())

    camera_supervisor.on_state_change = _on_camera_state_change
    camera_supervisor.on_frame = vision_pipeline.process_frame
    vision_pipeline.on_event = _on_vision_event
    vision_pipeline.on_frame_for_recorder = lambda f, m: recorder.push_frame(f, m, camera_supervisor.target_fps)
    recorder.on_clip_saved = _on_clip_saved

    async def _on_presence_mode(new_mode: str, label: str) -> None:
        await db.set_setting("mode", new_mode)
        vision_pipeline.update_config({"mode": new_mode})
        evt = await db.add_event("PRESENCE_AUTO_MODE", label)
        await ws_hub.broadcast({"type": "event", "event": evt})

    async def _on_timelapse_saved(meta: dict[str, Any]) -> None:
        clip = await db.add_clip(
            filename=meta["filename"],
            thumb_path=meta["thumb_path"],
            media_type="video",
            trigger_type="TIMELAPSE",
            duration_sec=meta["duration_sec"],
            size_bytes=meta["size_bytes"],
        )
        evt = await db.add_event("TIMELAPSE_BUILT", f"Daily timelapse ready ({meta['frames']} frames)", clip_id=clip["id"])
        await ws_hub.broadcast({"type": "event", "event": evt})

    camera_supervisor.start()
    telemetry_task = asyncio.create_task(_telemetry_broadcast_loop())
    retention_task = asyncio.create_task(retention_worker_loop())
    presence_task = asyncio.create_task(presence_armer.loop(_on_presence_mode))
    timelapse_task = asyncio.create_task(
        timelapse_manager.worker_loop(
            lambda: camera_supervisor.get_latest_frame() if camera_supervisor.state == "LIVE" else None,
            _on_timelapse_saved,
        )
    )

    logger.info("NOVA Sentinel v%s started on port %d", settings.APP_VERSION, settings.PORT)
    yield

    telemetry_task.cancel()
    retention_task.cancel()
    presence_task.cancel()
    timelapse_task.cancel()
    recorder.stop_recording()
    camera_supervisor.stop()
    await db.close()
    logger.info("NOVA Sentinel shut down cleanly.")


app = FastAPI(
    title="NOVA Sentinel",
    version=settings.APP_VERSION,
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)

# Register API routers
app.include_router(auth_routes.router)
app.include_router(camera_routes.router)
app.include_router(media_routes.router)
app.include_router(zone_routes.router)
app.include_router(sensor_routes.router)
app.include_router(system_routes.router)


@app.get("/api/health")
async def health_ping():
    """Minimal unauthenticated liveness probe for Docker/Proxmox healthcheck."""
    return {"status": "ok", "app": settings.APP_NAME}


@app.websocket("/ws/telemetry")
async def ws_telemetry(websocket: WebSocket):
    user = await require_ws_auth(websocket)
    if not user:
        await websocket.close(code=4401)
        return
    await ws_hub.connect(websocket)
    try:
        # Push initial snapshot immediately
        await websocket.send_json(
            {
                "type": "telemetry",
                "server_time": now_display(),
                "camera": camera_supervisor.get_status(),
                "vision": vision_pipeline.get_telemetry(),
                "recorder": recorder.get_status(),
            }
        )
        while True:
            # Keepalive / ignore client pings
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await ws_hub.disconnect(websocket)


# Serve compiled Frontend SPA (frontend/dist) if present
if settings.FRONTEND_DIST.exists() and (settings.FRONTEND_DIST / "index.html").exists():
    assets_dir = settings.FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("ws/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate: Path = settings.FRONTEND_DIST / full_path
        if full_path and candidate.is_file() and settings.FRONTEND_DIST in candidate.resolve().parents:
            return FileResponse(str(candidate))
        return FileResponse(str(settings.FRONTEND_DIST / "index.html"))
else:
    @app.get("/")
    async def root_fallback():
        return {
            "app": settings.APP_NAME,
            "message": "Frontend not built yet. Run 'cd frontend && npm install && npm run build'.",
        }
