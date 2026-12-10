from __future__ import annotations

import logging
import platform
import threading
import time
from typing import Any, Callable

import cv2
import numpy as np

from backend.camera.discovery import CameraDevice, discover_cameras
from backend.camera.night_boost import NightBoostProcessor
from backend.config import settings
from backend.database import now_display

logger = logging.getLogger("nova.camera.supervisor")


def render_tactical_placeholder(
    state: str,
    auto_connect: bool = True,
    width: int = 1280,
    height: int = 720,
) -> np.ndarray:
    """Generate a clean Monochrome Tactical placeholder frame for DISCONNECTED / PRIVACY_OFF / ERROR."""
    frame = np.full((height, width, 3), 5, dtype=np.uint8)  # #050505 matte black

    # Subtle tactical grid
    grid_color = (20, 20, 20)
    step = 64
    for x in range(0, width, step):
        cv2.line(frame, (x, 0), (x, height), grid_color, 1)
    for y in range(0, height, step):
        cv2.line(frame, (0, y), (width, y), grid_color, 1)

    # Center crosshair
    cx, cy = width // 2, height // 2 - 20
    cross_color = (58, 58, 58)
    cv2.circle(frame, (cx, cy), 42, cross_color, 1, cv2.LINE_AA)
    cv2.line(frame, (cx - 64, cy), (cx - 16, cy), cross_color, 1)
    cv2.line(frame, (cx + 16, cy), (cx + 64, cy), cross_color, 1)
    cv2.line(frame, (cx, cy - 64), (cx, cy - 16), cross_color, 1)
    cv2.line(frame, (cx, cy + 16), (cx, cy + 64), cross_color, 1)

    if state == "PRIVACY_OFF":
        headline = "PRIVACY MODE // CAMERA OFF"
        sub = "Hardware device released (Physical LED OFF) - Auto-Connect paused"
    elif state == "CONNECTING":
        headline = "INITIALIZING // CONNECTING CAMERA"
        sub = "Negotiating video capture stream..."
    elif state == "ERROR":
        headline = "DEVICE BUSY // RETRYING CONNECTION"
        sub = "Camera detected but busy or unreadable - automatic backoff active"
    else:
        headline = "NO SIGNAL // CAMERA DISCONNECTED"
        sub = f"Waiting for USB camera hot-plug (Auto-Connect: {'ON' if auto_connect else 'OFF'})"

    font = cv2.FONT_HERSHEY_SIMPLEX
    (tw, _), _ = cv2.getTextSize(headline, font, 0.9, 2)
    cv2.putText(
        frame,
        headline,
        ((width - tw) // 2, cy + 95),
        font,
        0.9,
        (240, 240, 240),
        2,
        cv2.LINE_AA,
    )

    (sw, _), _ = cv2.getTextSize(sub, font, 0.55, 1)
    cv2.putText(
        frame,
        sub,
        ((width - sw) // 2, cy + 132),
        font,
        0.55,
        (135, 135, 135),
        1,
        cv2.LINE_AA,
    )

    # Corner tactical brackets
    b_len = 26
    b_col = (70, 70, 70)
    m = 28
    # TL
    cv2.line(frame, (m, m), (m + b_len, m), b_col, 1)
    cv2.line(frame, (m, m), (m, m + b_len), b_col, 1)
    # TR
    cv2.line(frame, (width - m, m), (width - m - b_len, m), b_col, 1)
    cv2.line(frame, (width - m, m), (width - m, m + b_len), b_col, 1)
    # BL
    cv2.line(frame, (m, height - m), (m + b_len, height - m), b_col, 1)
    cv2.line(frame, (m, height - m), (m, height - m - b_len), b_col, 1)
    # BR
    cv2.line(frame, (width - m, height - m), (width - m - b_len, height - m), b_col, 1)
    cv2.line(frame, (width - m, height - m), (width - m, height - m - b_len), b_col, 1)

    ts = now_display()
    cv2.putText(frame, "NOVA SENTINEL // STANDBY", (m + 12, m + 26), font, 0.5, (120, 120, 120), 1, cv2.LINE_AA)
    cv2.putText(frame, ts, (width - 280, m + 26), font, 0.5, (120, 120, 120), 1, cv2.LINE_AA)
    return frame


class CameraSupervisor:
    """
    Zero-crash USB Hot-Plug Camera Supervisor & State Machine.
    States: DISCONNECTED | CONNECTING | LIVE | PRIVACY_OFF | ERROR
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._io_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._discovery_thread: threading.Thread | None = None

        self._cap: cv2.VideoCapture | None = None
        self.state: str = "DISCONNECTED"
        self.camera_enabled: bool = True
        self.auto_connect: bool = True
        self.preferred_camera: str = ""
        self.preferred_device: str = ""
        self.active_device: str | None = None
        self.active_name: str = ""
        self.resolution: tuple[int, int] = (1280, 720)
        self.target_fps: int = 15
        self.actual_fps: float = 0.0
        self.night_boost_mode: str = "auto"
        self.night_boost_active: bool = False
        self.mirror: bool = False

        self.devices: list[CameraDevice] = []
        self.rtsp_cameras: list[dict[str, str]] = []
        self._night_boost = NightBoostProcessor()

        # Latest raw and JPEG-encoded frames
        self._latest_frame: np.ndarray | None = None
        self._latest_jpeg: bytes | None = None
        self._frame_seq: int = 0
        self._frame_cond = threading.Condition()

        # Callbacks injected by main orchestrator
        self.on_frame: Callable[[np.ndarray, float], np.ndarray] | None = None
        self.on_state_change: Callable[[str, str, str], None] | None = None

        # Pending manual switch request
        self._switch_requested: bool = False
        self._last_error_retry: float = 0.0

    def configure(
        self,
        *,
        camera_enabled: bool | None = None,
        auto_connect: bool | None = None,
        preferred_camera: str | None = None,
        preferred_device: str | None = None,
        resolution: str | None = None,
        fps: int | None = None,
        night_boost: str | None = None,
        mirror: bool | None = None,
        rtsp_cameras: list[dict[str, str]] | None = None,
    ) -> None:
        with self._lock:
            need_reopen = False
            if camera_enabled is not None:
                self.camera_enabled = bool(camera_enabled)
                if not self.camera_enabled:
                    self._release_cap_locked()
                    self._set_state_locked("PRIVACY_OFF", "Camera hardware released by operator")
                elif self.state == "PRIVACY_OFF":
                    self._set_state_locked("DISCONNECTED", "Camera power enabled")
            if auto_connect is not None:
                self.auto_connect = bool(auto_connect)
            if preferred_camera is not None:
                self.preferred_camera = preferred_camera
            if preferred_device is not None:
                if preferred_device != self.active_device:
                    self.preferred_device = preferred_device
                    need_reopen = True
            if resolution:
                try:
                    w_str, h_str = resolution.lower().split("x")
                    new_res = (int(w_str), int(h_str))
                    if new_res != self.resolution:
                        self.resolution = new_res
                        need_reopen = True
                except Exception:
                    pass
            if fps is not None:
                new_fps = max(5, min(30, int(fps)))
                if new_fps != self.target_fps:
                    self.target_fps = new_fps
                    need_reopen = True
            if night_boost is not None:
                self.night_boost_mode = night_boost
            if mirror is not None:
                self.mirror = bool(mirror)
            if rtsp_cameras is not None:
                self.rtsp_cameras = [
                    {"name": str(c.get("name", "IP Camera")).strip(), "url": str(c.get("url", "")).strip()}
                    for c in rtsp_cameras
                    if str(c.get("url", "")).strip()
                ]

            if need_reopen and self.camera_enabled:
                self._switch_requested = True

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._discovery_thread = threading.Thread(target=self._discovery_loop, name="CamDiscovery", daemon=True)
        self._discovery_thread.start()
        self._thread = threading.Thread(target=self._capture_loop, name="CamSupervisor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            self._release_cap_locked()
        if self._thread:
            self._thread.join(timeout=3.0)
        if self._discovery_thread:
            self._discovery_thread.join(timeout=3.0)

    def refresh_devices_now(self) -> list[dict[str, Any]]:
        with self._io_lock:
            with self._lock:
                act_dev = self.active_device if self.state in ("LIVE", "CONNECTING") else None
                act_name = self.active_name if self.state in ("LIVE", "CONNECTING") else None
            found = discover_cameras(active_device=act_dev, active_name=act_name)
            with self._lock:
                combined = list(found)
                for idx, rc in enumerate(self.rtsp_cameras, start=100):
                    combined.append(
                        CameraDevice(
                            device=rc["url"],
                            name=f"[RTSP] {rc['name']}",
                            index=idx,
                            available=True,
                        )
                    )
                self.devices = combined
                return [d.to_dict() for d in self.devices]

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self.state,
                "camera_enabled": self.camera_enabled,
                "auto_connect": self.auto_connect,
                "active_device": self.active_device,
                "active_name": self.active_name,
                "preferred_camera": self.preferred_camera,
                "preferred_device": self.preferred_device,
                "resolution": f"{self.resolution[0]}x{self.resolution[1]}",
                "target_fps": self.target_fps,
                "actual_fps": round(self.actual_fps, 1),
                "night_boost_mode": self.night_boost_mode,
                "night_boost_active": self.night_boost_active,
                "mirror": self.mirror,
                "devices": [d.to_dict() for d in self.devices],
            }

    def get_latest_frame(self) -> np.ndarray | None:
        with self._lock:
            return None if self._latest_frame is None else self._latest_frame.copy()

    def get_latest_jpeg(self) -> tuple[bytes | None, int]:
        with self._frame_cond:
            return self._latest_jpeg, self._frame_seq

    def wait_for_jpeg(self, last_seq: int, timeout: float = 1.5) -> tuple[bytes | None, int]:
        with self._frame_cond:
            if self._frame_seq == last_seq:
                self._frame_cond.wait(timeout=timeout)
            return self._latest_jpeg, self._frame_seq

    def _set_state_locked(self, new_state: str, detail: str = "") -> None:
        if self.state == new_state:
            return
        old = self.state
        self.state = new_state
        if new_state != "LIVE":
            self.actual_fps = 0.0
            self.night_boost_active = False
        logger.info("Camera state: %s -> %s (%s)", old, new_state, detail)
        if self.on_state_change:
            try:
                self.on_state_change(old, new_state, detail)
            except Exception as exc:
                logger.warning("on_state_change error: %s", exc)

    def _release_cap_locked(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        self.active_device = None
        self.active_name = ""

    def _pick_candidate_locked(self) -> CameraDevice | None:
        if not self.devices:
            return None
        # 1. Exact preferred_device match
        if self.preferred_device:
            for d in self.devices:
                if d.device == self.preferred_device:
                    return d
        # 2. Exact preferred_camera name match
        if self.preferred_camera:
            for d in self.devices:
                if d.name.lower() == self.preferred_camera.lower():
                    return d
        # 3. Auto-connect fallback to first valid capture device
        if self.auto_connect:
            return self.devices[0]
        return None

    def _open_camera_device(self, dev: CameraDevice) -> cv2.VideoCapture | None:
        is_win = platform.system().lower() == "windows"
        is_linux = platform.system().lower() == "linux"
        with self._io_lock:
            try:
                is_rtsp = dev.device.lower().startswith(("rtsp://", "http://", "https://"))
                if is_rtsp:
                    cap = cv2.VideoCapture(dev.device, cv2.CAP_FFMPEG)
                elif is_linux:
                    cap = cv2.VideoCapture(dev.device, cv2.CAP_V4L2)
                elif is_win:
                    cap = cv2.VideoCapture(dev.index, cv2.CAP_DSHOW)
                else:
                    cap = cv2.VideoCapture(dev.index)

                if not cap or not cap.isOpened():
                    if cap:
                        cap.release()
                    return None

                if not is_rtsp:
                    if is_linux:
                        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.resolution[0])
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.resolution[1])
                    cap.set(cv2.CAP_PROP_FPS, self.target_fps)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

                # Warmup read
                for _ in range(3):
                    ok, frame = cap.read()
                    if ok and frame is not None and frame.size > 0:
                        return cap
                    time.sleep(0.05)

                cap.release()
                return None
            except Exception as exc:
                logger.warning("Failed to open camera %s: %s", dev.device, exc)
                return None

    def _publish_frame(self, frame: np.ndarray, quality: int = 80) -> None:
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not ok:
            return
        jpeg_bytes = buf.tobytes()
        with self._lock:
            self._latest_frame = frame
        with self._frame_cond:
            self._latest_jpeg = jpeg_bytes
            self._frame_seq += 1
            self._frame_cond.notify_all()

    def _discovery_loop(self) -> None:
        is_win = platform.system().lower() == "windows"
        first_run = True
        while not self._stop_event.is_set():
            try:
                # On Windows DirectShow, avoid probing camera indices periodically while already LIVE
                if not (is_win and not first_run and self.state == "LIVE"):
                    self.refresh_devices_now()
                    first_run = False
            except Exception as exc:
                logger.debug("Discovery error: %s", exc)
            self._stop_event.wait(settings.DISCOVERY_INTERVAL_SEC)

    def _capture_loop(self) -> None:
        consecutive_fails = 0
        fps_counter = 0
        fps_window_start = time.monotonic()
        last_placeholder_ts = 0.0

        while not self._stop_event.is_set():
            # 1. Handle PRIVACY_OFF
            with self._lock:
                if not self.camera_enabled:
                    if self._cap is not None:
                        self._release_cap_locked()
                    self._set_state_locked("PRIVACY_OFF", "Privacy mode active")
                auto_c = self.auto_connect
                st = self.state
                res = self.resolution

            if st == "PRIVACY_OFF":
                now = time.monotonic()
                if now - last_placeholder_ts >= 1.0:
                    self._publish_frame(render_tactical_placeholder("PRIVACY_OFF", auto_c, res[0], res[1]), quality=75)
                    last_placeholder_ts = now
                time.sleep(0.15)
                continue

            # 2. Handle switch request
            with self._lock:
                if self._switch_requested:
                    self._switch_requested = False
                    self._release_cap_locked()
                    self._set_state_locked("DISCONNECTED", "Switching camera/settings")

            # 3. Connect if not currently open
            with self._lock:
                has_cap = self._cap is not None and self._cap.isOpened()

            if not has_cap:
                now = time.monotonic()
                with self._lock:
                    if self.state == "ERROR" and (now - self._last_error_retry) < 5.0:
                        candidate = None
                    else:
                        candidate = self._pick_candidate_locked()
                    auto_c = self.auto_connect
                    res = self.resolution

                if candidate is None:
                    with self._lock:
                        if self.state not in ("ERROR", "PRIVACY_OFF"):
                            self._set_state_locked("DISCONNECTED", "No camera available")
                        cur_state = self.state
                    if now - last_placeholder_ts >= 1.0:
                        self._publish_frame(render_tactical_placeholder(cur_state, auto_c, res[0], res[1]), quality=75)
                        last_placeholder_ts = now
                    time.sleep(0.2)
                    continue

                with self._lock:
                    self._set_state_locked("CONNECTING", f"Opening {candidate.name} ({candidate.device})")

                cap = self._open_camera_device(candidate)
                if cap is None:
                    with self._lock:
                        self._last_error_retry = time.monotonic()
                        self._set_state_locked("ERROR", f"Unable to open {candidate.name} ({candidate.device})")
                    continue

                with self._lock:
                    self._cap = cap
                    self.active_device = candidate.device
                    self.active_name = candidate.name
                    self.preferred_camera = candidate.name
                    consecutive_fails = 0
                    fps_counter = 0
                    fps_window_start = time.monotonic()
                    self._set_state_locked("LIVE", f"Connected to {candidate.name} ({candidate.device})")

            # 4. Read live frame
            frame_start = time.monotonic()
            with self._lock:
                cap_ref = self._cap
                nb_mode = self.night_boost_mode
                target_fps = self.target_fps
                do_mirror = self.mirror

            if cap_ref is None:
                continue

            try:
                ok, frame = cap_ref.read()
            except Exception:
                ok, frame = False, None

            if not ok or frame is None or frame.size == 0:
                consecutive_fails += 1
                if consecutive_fails >= 6:
                    with self._lock:
                        old_name = self.active_name
                        self._release_cap_locked()
                        self._set_state_locked("DISCONNECTED", f"Camera unplugged or lost signal ({old_name})")
                    consecutive_fails = 0
                else:
                    time.sleep(0.05)
                continue

            consecutive_fails = 0

            if do_mirror:
                frame = cv2.flip(frame, 1)

            # Apply Night Boost if enabled/auto
            frame, nb_active = self._night_boost.process(frame, nb_mode)
            with self._lock:
                self.night_boost_active = nb_active

            # Pass frame through vision + recording pipeline
            if self.on_frame:
                try:
                    processed = self.on_frame(frame, frame_start)
                    if processed is not None:
                        frame = processed
                except Exception as exc:
                    logger.debug("Vision pipeline frame error: %s", exc)

            self._publish_frame(frame, quality=80)

            # FPS calculation & pacing
            fps_counter += 1
            elapsed_window = time.monotonic() - fps_window_start
            if elapsed_window >= 1.5:
                with self._lock:
                    self.actual_fps = fps_counter / elapsed_window
                fps_counter = 0
                fps_window_start = time.monotonic()

            frame_budget = 1.0 / max(5, target_fps)
            spent = time.monotonic() - frame_start
            if spent < frame_budget:
                time.sleep(frame_budget - spent)


camera_supervisor = CameraSupervisor()
