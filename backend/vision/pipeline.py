from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

import numpy as np

from backend.vision.door_detector import DoorStateDetector
from backend.vision.light_detector import LightSourceTracker
from backend.vision.motion import ROIMotionGate
from backend.vision.person_detector import PersonDetection, PersonDetector

logger = logging.getLogger("nova.vision.pipeline")


class VisionPipeline:
    """
    Event-Triggered 3-Stage Vision Pipeline:
    - Stage 1: Fast Motion Gate on Door ROI (~5 FPS, <1% CPU)
    - Stage 2: YOLOv8n ONNX CPU Person Detector + Tripwire Tracker (2-4 FPS only when motion active)
    - Stage 3: Door Open/Close Baseline Detector (2 FPS)
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.motion_gate = ROIMotionGate()
        self.person_detector = PersonDetector()
        self.door_detector = DoorStateDetector()
        self.light_tracker = LightSourceTracker()

        # Runtime settings cache (synced from SQLite)
        self.mode: str = "ARMED"
        self.light_tracking_enabled: bool = True
        self.roi_box: dict[str, Any] = {"x": 0.18, "y": 0.12, "w": 0.64, "h": 0.78}
        self.door_box: dict[str, Any] = {"x": 0.25, "y": 0.15, "w": 0.14, "h": 0.70}
        self.tripwire: dict[str, Any] = {"x1": 0.22, "y1": 0.55, "x2": 0.78, "y2": 0.55, "direction": "OUTSIDE_TO_INSIDE"}
        self.motion_sensitivity: float = 0.5
        self.ai_confidence: float = 0.55
        self.door_threshold: float = 0.18

        # Live telemetry state
        self.motion_active: bool = False
        self.motion_score: float = 0.0
        self.detections: list[PersonDetection] = []
        self.door_state: str = "CLOSED"
        self.door_score: float = 0.0

        # Scheduling timestamps
        self._last_motion_ts: float = 0.0
        self._last_ai_ts: float = 0.0
        self._last_door_ts: float = 0.0
        self._last_light_ts: float = 0.0
        self._glare_suppressed: bool = False
        self._motion_hold_until: float = 0.0
        self._last_person_event_ts: float = 0.0

        # Callbacks injected by orchestrator
        self.on_event: Callable[[str, str, float | None, str | None, np.ndarray | None], None] | None = None
        self.on_frame_for_recorder: Callable[[np.ndarray, bool], None] | None = None

    def update_config(self, cfg: dict[str, Any]) -> None:
        with self._lock:
            if "mode" in cfg:
                self.mode = str(cfg["mode"]).upper()
            if "roi_box" in cfg and isinstance(cfg["roi_box"], dict):
                self.roi_box = cfg["roi_box"]
            if "door_box" in cfg and isinstance(cfg["door_box"], dict):
                self.door_box = cfg["door_box"]
            if "tripwire" in cfg and isinstance(cfg["tripwire"], dict):
                self.tripwire = cfg["tripwire"]
            if "motion_sensitivity" in cfg:
                self.motion_sensitivity = float(cfg["motion_sensitivity"])
            if "ai_confidence" in cfg:
                self.ai_confidence = float(cfg["ai_confidence"])
            if "door_threshold" in cfg:
                self.door_threshold = float(cfg["door_threshold"])
            if "light_tracking_enabled" in cfg:
                self.light_tracking_enabled = bool(cfg["light_tracking_enabled"])

    def calibrate_door(self, frame: np.ndarray) -> bool:
        with self._lock:
            ok = self.door_detector.calibrate_closed_baseline(frame, self.door_box)
            if ok:
                self.door_state = self.door_detector.state
            return ok

    def apply_hardware_door_sensor(self, state: str) -> str | None:
        with self._lock:
            evt = self.door_detector.apply_hardware_sensor(state)
            self.door_state = self.door_detector.state
            return evt

    def get_telemetry(self) -> dict[str, Any]:
        with self._lock:
            light_t = self.light_tracker.get_telemetry()
            return {
                "mode": self.mode,
                "motion_active": self.motion_active,
                "motion_score": self.motion_score,
                "door_state": self.door_state,
                "door_calibrated": self.door_detector.calibrated,
                "door_score": self.door_score,
                "ai_backend": self.person_detector.backend_name,
                "detections": [d.to_dict() for d in self.detections],
                "light_state": light_t["light_state"],
                "mean_luma": light_t["mean_luma"],
                "light_hotspots": light_t["hotspots"],
            }

    def process_frame(self, frame: np.ndarray, now: float) -> np.ndarray:
        with self._lock:
            roi_box = dict(self.roi_box)
            door_box = dict(self.door_box)
            tripwire = dict(self.tripwire)
            motion_sens = self.motion_sensitivity
            ai_conf = self.ai_confidence
            door_thresh = self.door_threshold
            mode = self.mode
            light_enabled = self.light_tracking_enabled

        # Stage 0: Light & Illumination Source Tracker (~2 FPS, <0.2% CPU)
        if (now - self._last_light_ts) >= 0.5:
            self._last_light_ts = now
            l_evt, l_label, glare_supp = self.light_tracker.evaluate(frame, now, enabled=light_enabled)
            self._glare_suppressed = glare_supp
            if l_evt and self.on_event:
                attach_frame = frame.copy() if (l_evt == "FLASHLIGHT_ALERT" or mode == "ARMED") else None
                self.on_event(l_evt, l_label, None, None, attach_frame)

        # Stage 1: Motion Gate (~5 FPS, suppressed during sudden global light switches)
        if (now - self._last_motion_ts) >= 0.2:
            self._last_motion_ts = now
            moved, mscore = self.motion_gate.detect(frame, roi_box, motion_sens)
            if self._glare_suppressed:
                moved = False
            with self._lock:
                self.motion_score = mscore
                if moved:
                    self._motion_hold_until = now + 2.5
                self.motion_active = now <= self._motion_hold_until

        # Stage 2: Person Detection (~3 FPS, ONLY when motion active)
        if self.motion_active and (now - self._last_ai_ts) >= 0.33:
            self._last_ai_ts = now
            dets, crossings = self.person_detector.detect(
                frame, conf_thresh=ai_conf, tripwire=tripwire
            )
            with self._lock:
                self.detections = dets

            if dets and mode == "ARMED":
                top_conf = max(d.confidence for d in dets)
                if (now - self._last_person_event_ts) >= 8.0:
                    self._last_person_event_ts = now
                    if self.on_event:
                        self.on_event(
                            "PERSON_DETECTED",
                            f"Person detected in door zone ({int(top_conf * 100)}%)",
                            top_conf,
                            None,
                            frame.copy(),
                        )
            for cr in crossings:
                if mode == "ARMED" and self.on_event:
                    direction = "ENTERED" if cr == "PERSON_ENTERED" else "EXITED"
                    self.on_event(
                        cr,
                        f"Person {direction.lower()} doorway",
                        None,
                        direction,
                        frame.copy(),
                    )
        elif not self.motion_active:
            with self._lock:
                if self.detections:
                    self.detections = []

        # Stage 3: Door Open/Close Detector (~2 FPS)
        if (now - self._last_door_ts) >= 0.5:
            self._last_door_ts = now
            d_state, d_evt, d_score = self.door_detector.evaluate(frame, door_box, door_thresh)
            with self._lock:
                self.door_state = d_state
                self.door_score = d_score
            if d_evt and self.on_event:
                self.on_event(
                    d_evt,
                    f"Door status changed to {d_state}",
                    None,
                    None,
                    frame.copy() if d_evt == "DOOR_OPENED" else None,
                )

        # Feed frame into ring buffer & active recorder
        if self.on_frame_for_recorder:
            self.on_frame_for_recorder(frame, self.motion_active)

        return frame


vision_pipeline = VisionPipeline()
