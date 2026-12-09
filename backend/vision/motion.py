from __future__ import annotations

from typing import Any

import cv2
import numpy as np


class ROIMotionGate:
    """Stage 1: Ultra-lightweight motion gate inside normalized Door ROI Box (< 1% CPU)."""

    def __init__(self) -> None:
        self._prev_gray: np.ndarray | None = None
        self._last_roi_key: tuple[float, float, float, float] | None = None

    def reset(self) -> None:
        self._prev_gray = None

    def detect(
        self,
        frame: np.ndarray,
        roi_box: dict[str, Any],
        sensitivity: float = 0.5,
    ) -> tuple[bool, float]:
        h, w = frame.shape[:2]
        rx = max(0.0, min(0.95, float(roi_box.get("x", 0.15))))
        ry = max(0.0, min(0.95, float(roi_box.get("y", 0.10))))
        rw = max(0.05, min(1.0 - rx, float(roi_box.get("w", 0.70))))
        rh = max(0.05, min(1.0 - ry, float(roi_box.get("h", 0.80))))

        roi_key = (round(rx, 3), round(ry, 3), round(rw, 3), round(rh, 3))
        if roi_key != self._last_roi_key:
            self._prev_gray = None
            self._last_roi_key = roi_key

        x1, y1 = int(rx * w), int(ry * h)
        x2, y2 = int((rx + rw) * w), int((ry + rh) * h)
        crop = frame[y1:y2, x1:x2]
        if crop.size == 0:
            return False, 0.0

        small = cv2.resize(crop, (160, 120), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (9, 9), 0)

        if self._prev_gray is None:
            self._prev_gray = gray
            return False, 0.0

        diff = cv2.absdiff(self._prev_gray, gray)
        # Blend slowly so gradual lighting changes don't cause false alarms
        self._prev_gray = cv2.addWeighted(self._prev_gray, 0.85, gray, 0.15, 0)

        # Sensitivity 0.1 (low) -> threshold 38; 0.9 (high) -> threshold 12
        sens = max(0.1, min(0.95, float(sensitivity)))
        pixel_thresh = int(42 - sens * 30)
        _, thresh = cv2.threshold(diff, pixel_thresh, 255, cv2.THRESH_BINARY)
        changed_ratio = float(np.count_nonzero(thresh)) / float(thresh.size)

        # Area threshold inversely proportional to sensitivity
        min_area_ratio = max(0.004, 0.032 * (1.0 - sens * 0.85))
        return changed_ratio >= min_area_ratio, round(changed_ratio, 4)
