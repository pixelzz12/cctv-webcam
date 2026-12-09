from __future__ import annotations

import json
import logging
import time
from typing import Any

import cv2
import httpx
import numpy as np

from backend.database import db, now_iso

logger = logging.getLogger("nova.integrations.n8n")


class N8NNotifier:
    def __init__(self) -> None:
        self._last_sent: dict[str, float] = {}
        self.last_status: str = "IDLE"
        self.last_error: str = ""

    async def send_alert(
        self,
        event_type: str,
        label: str,
        *,
        confidence: float | None = None,
        direction: str | None = None,
        door_state: str = "CLOSED",
        mode: str = "ARMED",
        frame: np.ndarray | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        webhook_url = str(await db.get_setting("n8n_webhook_url", "") or "").strip()
        if not webhook_url:
            self.last_status = "UNCONFIGURED"
            return {"sent": False, "reason": "N8N_WEBHOOK_URL not configured"}

        cooldown = int(await db.get_setting("alert_cooldown_sec", 45))
        now = time.monotonic()
        if not force:
            prev = self._last_sent.get(event_type, 0.0)
            if (now - prev) < cooldown:
                return {"sent": False, "reason": "cooldown"}

        payload = {
            "source": "NOVA Sentinel",
            "event_type": event_type,
            "label": label,
            "confidence": confidence,
            "direction": direction,
            "door_state": door_state,
            "mode": mode,
            "timestamp": now_iso(),
        }

        files = None
        if frame is not None:
            ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            if ok:
                files = {"snapshot": ("sentinel_alert.jpg", buf.tobytes(), "image/jpeg")}

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                if files:
                    resp = await client.post(
                        webhook_url,
                        data={"payload": json.dumps(payload)},
                        files=files,
                    )
                else:
                    resp = await client.post(webhook_url, json=payload)

            if 200 <= resp.status_code < 300:
                self._last_sent[event_type] = now
                self.last_status = "OK"
                self.last_error = ""
                return {"sent": True, "status_code": resp.status_code}
            else:
                self.last_status = f"HTTP_{resp.status_code}"
                self.last_error = resp.text[:200]
                return {"sent": False, "status_code": resp.status_code, "error": self.last_error}
        except Exception as exc:
            self.last_status = "ERROR"
            self.last_error = str(exc)[:200]
            logger.warning("n8n webhook error: %s", exc)
            return {"sent": False, "error": self.last_error}


n8n_notifier = N8NNotifier()
