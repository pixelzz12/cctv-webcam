from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.auth import require_sensor_key
from backend.camera.supervisor import camera_supervisor
from backend.database import db
from backend.integrations.n8n_notifier import n8n_notifier
from backend.recording.recorder import recorder
from backend.vision.pipeline import vision_pipeline
from backend.ws_hub import ws_hub

router = APIRouter(prefix="/api/sensors", tags=["sensors"])


class DoorSensorPayload(BaseModel):
    state: str  # OPEN | CLOSED
    sensor_id: str = "esp32-door-01"


@router.post("/door")
async def receive_door_sensor(body: DoorSensorPayload, _=Depends(require_sensor_key)):
    st = body.state.upper()
    if st not in ("OPEN", "CLOSED"):
        raise HTTPException(status_code=400, detail="state must be OPEN or CLOSED")

    evt_type = vision_pipeline.apply_hardware_door_sensor(st)
    if evt_type:
        label = f"Hardware sensor ({body.sensor_id}): Door {st}"
        evt = await db.add_event(evt_type, label)
        await ws_hub.broadcast({"type": "event", "event": evt})
        if st == "OPEN" and vision_pipeline.mode == "ARMED":
            frame = camera_supervisor.get_latest_frame()
            if camera_supervisor.state == "LIVE":
                recorder.start_recording(
                    trigger_type="DOOR",
                    manual=False,
                    fps=camera_supervisor.target_fps,
                    thumb_frame=frame,
                )
            await n8n_notifier.send_alert(
                "DOOR_OPENED",
                label,
                door_state="OPEN",
                mode=vision_pipeline.mode,
                frame=frame,
            )

    return {"status": "ok", "door_state": vision_pipeline.door_state}
