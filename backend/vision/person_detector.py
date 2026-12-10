from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.config import settings

logger = logging.getLogger("nova.vision.person")


@dataclass
class PersonDetection:
    track_id: int
    x1: float  # normalized 0..1
    y1: float
    x2: float
    y2: float
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.track_id,
            "label": "PERSON",
            "x1": round(self.x1, 4),
            "y1": round(self.y1, 4),
            "x2": round(self.x2, 4),
            "y2": round(self.y2, 4),
            "confidence": round(self.confidence, 3),
        }


def _side_of_line(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    return (x2 - x1) * (py - y1) - (y2 - y1) * (px - x1)


class CentroidTripwireTracker:
    """Lightweight centroid tracker for Person IDs & tripwire crossing direction."""

    def __init__(self, max_dist: float = 0.18, max_age_sec: float = 2.0) -> None:
        self._next_id = 1
        self._tracks: dict[int, dict[str, Any]] = {}
        self._max_dist = max_dist
        self._max_age_sec = max_age_sec

    def update(
        self,
        boxes: list[tuple[float, float, float, float, float]],
        tripwire: dict[str, Any] | None = None,
    ) -> tuple[list[PersonDetection], list[str]]:
        now = time.monotonic()
        # Prune stale tracks
        stale = [tid for tid, t in self._tracks.items() if (now - t["seen"]) > self._max_age_sec]
        for tid in stale:
            self._tracks.pop(tid, None)

        used_tracks: set[int] = set()
        results: list[PersonDetection] = []
        crossings: list[str] = []

        tx1 = float((tripwire or {}).get("x1", 0.2))
        ty1 = float((tripwire or {}).get("y1", 0.55))
        tx2 = float((tripwire or {}).get("x2", 0.8))
        ty2 = float((tripwire or {}).get("y2", 0.55))
        direction_mode = str((tripwire or {}).get("direction", "OUTSIDE_TO_INSIDE"))

        for (x1, y1, x2, y2, conf) in boxes:
            cx, cy = (x1 + x2) * 0.5, (y1 + y2) * 0.5
            best_tid = None
            best_dist = self._max_dist

            for tid, tr in self._tracks.items():
                if tid in used_tracks:
                    continue
                d = math.hypot(cx - tr["cx"], cy - tr["cy"])
                if d < best_dist:
                    best_dist = d
                    best_tid = tid

            cur_side = _side_of_line(cx, cy, tx1, ty1, tx2, ty2)

            if best_tid is None:
                tid = self._next_id
                self._next_id += 1
                self._tracks[tid] = {
                    "cx": cx,
                    "cy": cy,
                    "side": cur_side,
                    "seen": now,
                    "crossed_at": 0.0,
                }
            else:
                tid = best_tid
                used_tracks.add(tid)
                tr = self._tracks[tid]
                prev_side = tr["side"]
                if prev_side != 0 and cur_side != 0 and (prev_side * cur_side < 0):
                    if (now - tr["crossed_at"]) > 2.5:
                        tr["crossed_at"] = now
                        entered = (prev_side < 0 < cur_side)
                        if direction_mode == "INSIDE_TO_OUTSIDE":
                            entered = not entered
                        crossings.append("PERSON_ENTERED" if entered else "PERSON_EXITED")
                tr["cx"] = cx
                tr["cy"] = cy
                tr["side"] = cur_side
                tr["seen"] = now

            results.append(PersonDetection(tid, x1, y1, x2, y2, conf))

        return results, crossings


class PersonDetector:
    """
    Stage 2: YOLOv8n ONNX Runtime CPU Person Detector (COCO class 0).
    Falls back gracefully to OpenCV HOG People Detector if yolov8n.onnx is unavailable.
    """

    def __init__(self, model_path: Path | None = None) -> None:
        self.model_path = model_path or settings.YOLO_MODEL_PATH
        self._session = None
        self._input_name: str = ""
        self._input_size: int = 640
        self.backend_name: str = "CONTOUR_FALLBACK"
        self._hog = None
        if hasattr(cv2, "HOGDescriptor") and hasattr(cv2, "HOGDescriptor_getDefaultPeopleDetector"):
            try:
                hog = cv2.HOGDescriptor()
                hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
                self._hog = hog
                self.backend_name = "HOG_FALLBACK"
            except Exception:
                self._hog = None
        self._bg_sub = cv2.createBackgroundSubtractorMOG2(history=120, varThreshold=36, detectShadows=False)
        self._tracker = CentroidTripwireTracker()
        self._load_lock = threading.Lock()
        self._try_load_onnx()

    def _try_load_onnx(self) -> None:
        with self._load_lock:
            if not self.model_path.exists():
                self.backend_name = "HOG_FALLBACK" if self._hog is not None else "CONTOUR_FALLBACK"
                return
            try:
                import onnxruntime as ort

                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 2
                opts.inter_op_num_threads = 1
                self._session = ort.InferenceSession(
                    str(self.model_path),
                    sess_options=opts,
                    providers=["CPUExecutionProvider"],
                )
                inp = self._session.get_inputs()[0]
                self._input_name = inp.name
                if len(inp.shape) == 4 and isinstance(inp.shape[2], int):
                    self._input_size = inp.shape[2]
                self.backend_name = "YOLOv8n_ONNX_CPU"
                logger.info("Loaded YOLOv8n ONNX model from %s", self.model_path)
            except Exception as exc:
                logger.warning("Failed to load ONNX model (%s), using HOG fallback.", exc)
                self._session = None
                self.backend_name = "HOG_FALLBACK" if self._hog is not None else "CONTOUR_FALLBACK"

    def reload_model(self) -> str:
        self._try_load_onnx()
        return self.backend_name

    def download_yolov8n_sync(self) -> tuple[bool, str]:
        """Download lightweight YOLOv8n ONNX (~12 MB) and hot-load into ONNX Runtime."""
        import httpx

        urls = [
            "https://huggingface.co/SpotLab/YOLOv8Detection/resolve/main/yolov8n.onnx",
            "https://huggingface.co/Kalray/yolov8/resolve/main/yolov8n.onnx",
        ]
        settings.ensure_dirs()
        tmp_path = self.model_path.with_suffix(".onnx.tmp")
        last_err = ""
        for url in urls:
            try:
                with httpx.Client(follow_redirects=True, timeout=60.0) as client:
                    with client.stream("GET", url) as resp:
                        if resp.status_code != 200:
                            last_err = f"HTTP {resp.status_code} from {url}"
                            continue
                        with open(tmp_path, "wb") as f:
                            for chunk in resp.iter_bytes(chunk_size=65536):
                                f.write(chunk)
                if tmp_path.exists() and tmp_path.stat().st_size > 4_000_000:
                    tmp_path.replace(self.model_path)
                    backend = self.reload_model()
                    if backend == "YOLOv8n_ONNX_CPU":
                        return True, f"Loaded {backend} ({round(self.model_path.stat().st_size / (1024 * 1024), 1)} MB)"
                    last_err = "Downloaded file failed ONNX validation"
            except Exception as exc:
                last_err = str(exc)
            finally:
                if tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass
        return False, last_err or "All download mirrors failed"

    def _detect_onnx(
        self, frame: np.ndarray, conf_thresh: float
    ) -> list[tuple[float, float, float, float, float]]:
        assert self._session is not None
        h, w = frame.shape[:2]
        sz = self._input_size

        # Letterbox resize
        scale = min(sz / w, sz / h)
        nw, nh = int(round(w * scale)), int(round(h * scale))
        resized = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((sz, sz, 3), 114, dtype=np.uint8)
        dw, dh = (sz - nw) // 2, (sz - nh) // 2
        canvas[dh : dh + nh, dw : dw + nw] = resized

        blob = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        blob = np.transpose(blob, (2, 0, 1))[None, ...]

        outputs = self._session.run(None, {self._input_name: blob})
        preds = outputs[0]
        if preds.ndim == 3:
            preds = preds[0]
        # YOLOv8 output is typically (84, 8400); transpose to (8400, 84)
        if preds.shape[0] < preds.shape[1]:
            preds = preds.T

        # COCO class 0 = person -> index 4
        person_scores = preds[:, 4]
        mask = person_scores >= conf_thresh
        filtered = preds[mask]
        scores = person_scores[mask]

        if len(filtered) == 0:
            return []

        boxes_xywh = filtered[:, :4]
        raw_boxes: list[list[int]] = []
        raw_scores: list[float] = []
        for (cx, cy, bw, bh), sc in zip(boxes_xywh, scores):
            x1 = (cx - bw / 2 - dw) / scale
            y1 = (cy - bh / 2 - dh) / scale
            x2 = (cx + bw / 2 - dw) / scale
            y2 = (cy + bh / 2 - dh) / scale
            raw_boxes.append([int(x1), int(y1), int(x2 - x1), int(y2 - y1)])
            raw_scores.append(float(sc))

        indices = cv2.dnn.NMSBoxes(raw_boxes, raw_scores, conf_thresh, 0.45)
        results: list[tuple[float, float, float, float, float]] = []
        if len(indices) > 0:
            for i in np.array(indices).flatten():
                bx, by, bw, bh = raw_boxes[int(i)]
                nx1 = max(0.0, min(1.0, bx / w))
                ny1 = max(0.0, min(1.0, by / h))
                nx2 = max(0.0, min(1.0, (bx + bw) / w))
                ny2 = max(0.0, min(1.0, (by + bh) / h))
                results.append((nx1, ny1, nx2, ny2, raw_scores[int(i)]))
        return results

    def _detect_hog(
        self, frame: np.ndarray, conf_thresh: float
    ) -> list[tuple[float, float, float, float, float]]:
        h, w = frame.shape[:2]
        scale = 640.0 / max(w, 1)
        small = cv2.resize(frame, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        rects, weights = self._hog.detectMultiScale(
            small, winStride=(8, 8), padding=(4, 4), scale=1.06
        )
        results: list[tuple[float, float, float, float, float]] = []
        for (x, y, bw, bh), wt in zip(rects, weights):
            conf = float(1.0 / (1.0 + math.exp(-float(wt))))
            if conf < conf_thresh:
                continue
            results.append(
                (
                    max(0.0, x / small.shape[1]),
                    max(0.0, y / small.shape[0]),
                    min(1.0, (x + bw) / small.shape[1]),
                    min(1.0, (y + bh) / small.shape[0]),
                    conf,
                )
            )
        return results

    def _detect_contour_fallback(
        self, frame: np.ndarray, conf_thresh: float
    ) -> list[tuple[float, float, float, float, float]]:
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA)
        fg = self._bg_sub.apply(small)
        fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        fg = cv2.dilate(fg, np.ones((7, 7), np.uint8), iterations=2)
        contours, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        results: list[tuple[float, float, float, float, float]] = []
        min_area = 320 * 180 * 0.025
        for c in contours:
            area = cv2.contourArea(c)
            if area < min_area:
                continue
            x, y, bw, bh = cv2.boundingRect(c)
            # Basic human-like vertical/blob proportion heuristic
            if bh / max(bw, 1) < 0.7:
                continue
            conf = min(0.89, 0.52 + (area / (320 * 180)) * 0.6)
            if conf < conf_thresh:
                continue
            results.append((x / 320.0, y / 180.0, (x + bw) / 320.0, (y + bh) / 180.0, conf))
        return results

    def detect(
        self,
        frame: np.ndarray,
        conf_thresh: float = 0.55,
        tripwire: dict[str, Any] | None = None,
    ) -> tuple[list[PersonDetection], list[str]]:
        if self._session is not None:
            raw = self._detect_onnx(frame, conf_thresh)
        elif self._hog is not None:
            raw = self._detect_hog(frame, conf_thresh)
        else:
            raw = self._detect_contour_fallback(frame, conf_thresh)
        return self._tracker.update(raw, tripwire=tripwire)
