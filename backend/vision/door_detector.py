from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.config import settings

logger = logging.getLogger("nova.vision.door")


class DoorStateDetector:
    """
    Stage 3: Door Open/Close detector using calibrated Door Seam Region baseline
    (grayscale + Canny edge comparison) with 1.0s debounce, plus optional hardware sensor override.
    """

    def __init__(self) -> None:
        self.baseline_path: Path = settings.DATA_DIR / "door_baseline.npz"
        self._baseline_gray: np.ndarray | None = None
        self._baseline_edges: np.ndarray | None = None
        self.state: str = "CLOSED"  # CLOSED | OPEN | UNKNOWN
        self.last_score: float = 0.0
        self.calibrated: bool = False
        self._candidate_state: str = "CLOSED"
        self._candidate_since: float = 0.0
        self._hw_override_until: float = 0.0
        self._load_baseline()

    def _load_baseline(self) -> None:
        if self.baseline_path.exists():
            try:
                data = np.load(str(self.baseline_path))
                self._baseline_gray = data["gray"]
                self._baseline_edges = data["edges"]
                self.calibrated = True
            except Exception as exc:
                logger.warning("Could not load door baseline: %s", exc)

    def _extract_features(
        self, frame: np.ndarray, door_box: dict[str, Any]
    ) -> tuple[np.ndarray, np.ndarray] | None:
        h, w = frame.shape[:2]
        rx = max(0.0, min(0.95, float(door_box.get("x", 0.25))))
        ry = max(0.0, min(0.95, float(door_box.get("y", 0.15))))
        rw = max(0.04, min(1.0 - rx, float(door_box.get("w", 0.14))))
        rh = max(0.05, min(1.0 - ry, float(door_box.get("h", 0.70))))
        crop = frame[int(ry * h) : int((ry + rh) * h), int(rx * w) : int((rx + rw) * w)]
        if crop.size == 0:
            return None
        small = cv2.resize(crop, (64, 128), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (5, 5), 0)
        # Normalize brightness so ambient shifts affect less
        mean_val = float(gray.mean()) or 1.0
        gray_norm = np.clip(gray.astype(np.float32) * (128.0 / mean_val), 0, 255).astype(np.uint8)
        edges = cv2.Canny(gray_norm, 50, 140)
        return gray_norm, edges

    def calibrate_closed_baseline(self, frame: np.ndarray, door_box: dict[str, Any]) -> bool:
        feats = self._extract_features(frame, door_box)
        if feats is None:
            return False
        gray, edges = feats
        self._baseline_gray = gray
        self._baseline_edges = edges
        self.calibrated = True
        self.state = "CLOSED"
        self.last_score = 0.0
        settings.ensure_dirs()
        np.savez_compressed(str(self.baseline_path), gray=gray, edges=edges)
        logger.info("Door CLOSED baseline saved to %s", self.baseline_path)
        return True

    def apply_hardware_sensor(self, door_state: str, ttl_seconds: float = 3600.0) -> str | None:
        normalized = "OPEN" if door_state.upper() == "OPEN" else "CLOSED"
        self._hw_override_until = time.monotonic() + ttl_seconds
        if normalized != self.state:
            self.state = normalized
            return "DOOR_OPENED" if normalized == "OPEN" else "DOOR_CLOSED"
        return None

    def evaluate(
        self,
        frame: np.ndarray,
        door_box: dict[str, Any],
        threshold: float = 0.18,
    ) -> tuple[str, str | None, float]:
        """Returns (current_state, transition_event_or_None, deviation_score)."""
        now = time.monotonic()
        if now < self._hw_override_until:
            return self.state, None, self.last_score

        if not self.calibrated or self._baseline_gray is None or self._baseline_edges is None:
            return self.state, None, 0.0

        feats = self._extract_features(frame, door_box)
        if feats is None:
            return self.state, None, 0.0

        gray, edges = feats
        gray_diff = float(np.mean(cv2.absdiff(self._baseline_gray, gray))) / 255.0
        edge_diff = float(np.mean(cv2.absdiff(self._baseline_edges, edges))) / 255.0
        score = round(gray_diff * 0.55 + edge_diff * 0.45, 4)
        self.last_score = score

        proposed = "OPEN" if score >= float(threshold) else "CLOSED"
        if proposed != self._candidate_state:
            self._candidate_state = proposed
            self._candidate_since = now
            return self.state, None, score

        # Debounce 1.0 second to avoid shadow flicker
        if proposed != self.state and (now - self._candidate_since) >= 1.0:
            self.state = proposed
            evt = "DOOR_OPENED" if proposed == "OPEN" else "DOOR_CLOSED"
            return self.state, evt, score

        return self.state, None, score
