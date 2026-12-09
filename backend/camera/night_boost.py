from __future__ import annotations

import cv2
import numpy as np


class NightBoostProcessor:
    """Software Low-Light Enhancer using CLAHE on LAB L-channel + gamma boost."""

    def __init__(self) -> None:
        self._clahe = cv2.createCLAHE(clipLimit=2.6, tileGridSize=(8, 8))
        self._gamma = 1.45
        self._lut = np.array(
            [((i / 255.0) ** (1.0 / self._gamma)) * 255 for i in range(256)],
            dtype=np.uint8,
        )
        self._auto_active = False

    @property
    def is_active(self) -> bool:
        return self._auto_active

    def process(self, frame: np.ndarray, mode: str = "auto") -> tuple[np.ndarray, bool]:
        mode = (mode or "off").lower()
        if mode == "off":
            self._auto_active = False
            return frame, False

        should_apply = mode == "on"
        if mode == "auto":
            # Measure luminance on downscaled grayscale for speed
            small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            mean_luma = float(gray.mean())
            # Hysteresis to prevent flicker
            if not self._auto_active and mean_luma < 62.0:
                self._auto_active = True
            elif self._auto_active and mean_luma > 82.0:
                self._auto_active = False
            should_apply = self._auto_active
        else:
            self._auto_active = True

        if not should_apply:
            return frame, False

        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        l_eq = self._clahe.apply(l_ch)
        enhanced = cv2.cvtColor(cv2.merge((l_eq, a_ch, b_ch)), cv2.COLOR_LAB2BGR)
        enhanced = cv2.LUT(enhanced, self._lut)
        return enhanced, True
