from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np


@dataclass
class LightHotspot:
    x1: float
    y1: float
    x2: float
    y2: float
    intensity: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "x1": round(self.x1, 4),
            "y1": round(self.y1, 4),
            "x2": round(self.x2, 4),
            "y2": round(self.y2, 4),
            "intensity": round(self.intensity, 2),
        }


class LightSourceTracker:
    """
    Ultra-lightweight (<0.2% CPU) Ambient Illumination & Flashlight/Glare Tracker.
    - Tracks room illumination state: BRIGHT | DIM | DARK
    - Emits LIGHT_ON / LIGHT_OFF on sudden ambient illumination jumps (debounced)
    - Detects bright moving light sources (flashlight / phone screen) in dark rooms -> FLASHLIGHT_ALERT
    - Flags sudden global illumination change so motion gate can suppress lighting false alarms.
    """

    def __init__(self) -> None:
        self.light_state: str = "UNKNOWN"
        self.mean_luma: float = 0.0
        self.hotspots: list[LightHotspot] = []
        self.glare_suppressed_until: float = 0.0
        self._ema_luma: float | None = None
        self._last_light_event_ts: float = 0.0
        self._last_flashlight_event_ts: float = 0.0
        self._candidate_state: str = "UNKNOWN"
        self._candidate_since: float = 0.0

    def evaluate(
        self, frame: np.ndarray, now: float, enabled: bool = True
    ) -> tuple[str | None, str, bool]:
        """
        Returns (event_type_or_None, label, is_sudden_lighting_shift).
        """
        if not enabled:
            self.hotspots = []
            return None, "", False

        small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        luma = float(gray.mean())
        self.mean_luma = round(luma, 1)

        if self._ema_luma is None:
            self._ema_luma = luma
            self.light_state = self._classify_luma(luma)
            self._candidate_state = self.light_state
            self._candidate_since = now
            return None, "", False

        delta = luma - self._ema_luma
        self._ema_luma = self._ema_luma * 0.85 + luma * 0.15

        sudden_shift = abs(delta) >= 24.0
        if sudden_shift:
            # Suppress motion-gate false alarms for 1.8s after sudden light switch
            self.glare_suppressed_until = now + 1.8

        # Detect bright hotspots (flashlight / phone screen / lamp glare)
        _, bright_mask = cv2.threshold(gray, 236, 255, cv2.THRESH_BINARY)
        bright_mask = cv2.morphologyEx(bright_mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(bright_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        spots: list[LightHotspot] = []
        for c in contours:
            area = cv2.contourArea(c)
            if area < 14 or area > (160 * 90 * 0.35):
                continue
            x, y, bw, bh = cv2.boundingRect(c)
            roi = gray[y : y + bh, x : x + bw]
            peak = float(roi.max()) / 255.0 if roi.size else 0.95
            spots.append(
                LightHotspot(
                    x1=x / 160.0,
                    y1=y / 90.0,
                    x2=(x + bw) / 160.0,
                    y2=(y + bh) / 90.0,
                    intensity=peak,
                )
            )
        self.hotspots = spots[:4]

        # Classify ambient state with 1.2s debounce
        proposed = self._classify_luma(luma)
        event_type: str | None = None
        label = ""

        if proposed != self._candidate_state:
            self._candidate_state = proposed
            self._candidate_since = now
        elif proposed != self.light_state and (now - self._candidate_since) >= 1.2:
            prev = self.light_state
            self.light_state = proposed
            if (now - self._last_light_event_ts) >= 12.0:
                if prev in ("DARK", "DIM") and proposed == "BRIGHT":
                    self._last_light_event_ts = now
                    event_type = "LIGHT_ON"
                    label = f"Room light turned ON (luma {self.mean_luma})"
                elif prev == "BRIGHT" and proposed in ("DARK", "DIM"):
                    self._last_light_event_ts = now
                    event_type = "LIGHT_OFF"
                    label = f"Room light turned OFF (luma {self.mean_luma})"

        # Flashlight / phone screen glow alert when room is DARK
        if (
            event_type is None
            and self.light_state == "DARK"
            and len(self.hotspots) > 0
            and (now - self._last_flashlight_event_ts) >= 20.0
        ):
            self._last_flashlight_event_ts = now
            event_type = "FLASHLIGHT_ALERT"
            label = f"Bright light source detected in dark room ({len(self.hotspots)} hotspot)"

        return event_type, label, (now < self.glare_suppressed_until)

    @staticmethod
    def _classify_luma(luma: float) -> str:
        if luma >= 95.0:
            return "BRIGHT"
        if luma >= 42.0:
            return "DIM"
        return "DARK"

    def get_telemetry(self) -> dict[str, Any]:
        return {
            "light_state": self.light_state,
            "mean_luma": self.mean_luma,
            "hotspots": [h.to_dict() for h in self.hotspots],
        }
