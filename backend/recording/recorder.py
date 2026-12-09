from __future__ import annotations

import collections
import logging
import os
import shutil
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from backend.config import settings

logger = logging.getLogger("nova.recording.recorder")
WIB = timezone(timedelta(hours=settings.TIMEZONE_OFFSET_HOURS))


def has_vaapi() -> bool:
    return os.path.exists("/dev/dri/renderD128") and shutil.which("ffmpeg") is not None


class SentinelRecorder:
    """
    Pre-Event Ring Buffer (4s compressed JPEG deque) + FFmpeg H.264/VAAPI MP4 Recorder.
    Cleanly finalizes MP4 on stop or sudden USB camera disconnect so files are never corrupted.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ring: collections.deque[bytes] = collections.deque(maxlen=75)
        self._proc: subprocess.Popen | None = None
        self._recording: bool = False
        self._manual: bool = False
        self._trigger_type: str = "MANUAL"
        self._started_at: float = 0.0
        self._last_motion_at: float = 0.0
        self._current_file: Path | None = None
        self._current_thumb: Path | None = None
        self._fps: int = settings.DEFAULT_FPS
        self._ffmpeg_path: str | None = shutil.which("ffmpeg")
        self._vaapi_available: bool = has_vaapi()
        self.on_clip_saved: Callable[[dict[str, Any]], None] | None = None

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._recording

    @property
    def is_manual(self) -> bool:
        with self._lock:
            return self._recording and self._manual

    @property
    def vaapi_available(self) -> bool:
        return self._vaapi_available

    @property
    def ffmpeg_available(self) -> bool:
        return self._ffmpeg_path is not None

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            dur = round(time.monotonic() - self._started_at, 1) if self._recording else 0.0
            return {
                "recording": self._recording,
                "manual": self._manual if self._recording else False,
                "trigger_type": self._trigger_type if self._recording else None,
                "duration_sec": dur,
                "vaapi": self._vaapi_available,
                "ffmpeg": self._ffmpeg_path is not None,
            }

    def _spawn_ffmpeg(self, out_path: Path, fps: int) -> subprocess.Popen | None:
        if not self._ffmpeg_path:
            return None
        base_in = [
            self._ffmpeg_path,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "image2pipe",
            "-vcodec",
            "mjpeg",
            "-framerate",
            str(fps),
            "-i",
            "-",
        ]
        # Try VAAPI on Linux if /dev/dri/renderD128 exists, else libx264 ultrafast
        if self._vaapi_available:
            cmd = base_in + [
                "-vaapi_device",
                "/dev/dri/renderD128",
                "-vf",
                "format=nv12,hwupload",
                "-c:v",
                "h264_vaapi",
                "-qp",
                "24",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
        else:
            cmd = base_in + [
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "24",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
        try:
            return subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
        except Exception as exc:
            logger.error("Failed to start FFmpeg: %s", exc)
            return None

    def start_recording(
        self,
        trigger_type: str = "MANUAL",
        manual: bool = False,
        fps: int = 15,
        thumb_frame: np.ndarray | None = None,
    ) -> bool:
        with self._lock:
            if self._recording:
                # If already auto-recording and user clicks manual, upgrade to manual
                if manual:
                    self._manual = True
                self._last_motion_at = time.monotonic()
                return True

            if not self._ffmpeg_path:
                logger.warning("FFmpeg binary not found; cannot record MP4.")
                return False

            settings.ensure_dirs()
            ts = datetime.now(WIB).strftime("%Y%m%d_%H%M%S")
            safe_trig = trigger_type.upper().replace(" ", "_")
            filename = f"sentinel_{ts}_{safe_trig}.mp4"
            out_path = settings.RECORDINGS_DIR / filename
            thumb_name = f"sentinel_{ts}_{safe_trig}.jpg"
            thumb_path = settings.THUMBS_DIR / thumb_name

            self._fps = max(5, min(30, int(fps)))
            proc = self._spawn_ffmpeg(out_path, self._fps)
            if proc is None:
                return False

            self._proc = proc
            self._recording = True
            self._manual = manual
            self._trigger_type = safe_trig
            self._started_at = time.monotonic()
            self._last_motion_at = self._started_at
            self._current_file = out_path
            self._current_thumb = thumb_path

            # Save thumbnail immediately if provided
            if thumb_frame is not None:
                try:
                    th = cv2.resize(thumb_frame, (480, 270), interpolation=cv2.INTER_AREA)
                    cv2.imwrite(str(thumb_path), th, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                except Exception:
                    pass

            # Flush pre-event ring buffer frames into FFmpeg stdin
            if not manual and self._ring and proc.stdin:
                for jpeg_bytes in list(self._ring):
                    try:
                        proc.stdin.write(jpeg_bytes)
                    except Exception:
                        break

            logger.info("Started recording %s (trigger=%s, manual=%s)", filename, safe_trig, manual)
            return True

    def push_frame(self, frame: np.ndarray, motion_active: bool, fps: int = 15) -> None:
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ok:
            return
        jpeg_bytes = buf.tobytes()

        should_stop = False
        with self._lock:
            # Adjust ring buffer length to ~PRE_EVENT_SECONDS
            desired_max = max(15, int(settings.PRE_EVENT_SECONDS * max(5, fps)))
            if self._ring.maxlen != desired_max:
                self._ring = collections.deque(self._ring, maxlen=desired_max)
            self._ring.append(jpeg_bytes)

            if not self._recording or self._proc is None:
                return

            now = time.monotonic()
            if motion_active:
                self._last_motion_at = now

            # Ensure thumbnail exists if not yet written
            if self._current_thumb and not self._current_thumb.exists():
                try:
                    th = cv2.resize(frame, (480, 270), interpolation=cv2.INTER_AREA)
                    cv2.imwrite(str(self._current_thumb), th, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                except Exception:
                    pass

            try:
                if self._proc.stdin:
                    self._proc.stdin.write(jpeg_bytes)
            except Exception as exc:
                logger.warning("FFmpeg write error: %s", exc)
                should_stop = True

            elapsed = now - self._started_at
            if not self._manual:
                if (now - self._last_motion_at) >= settings.POST_EVENT_SECONDS:
                    should_stop = True
                elif elapsed >= settings.MAX_CLIP_SECONDS:
                    should_stop = True
            else:
                # Cap manual recordings at 30 minutes to protect disk
                if elapsed >= 1800:
                    should_stop = True

        if should_stop:
            self.stop_recording()

    def stop_recording(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._recording:
                return None
            proc = self._proc
            out_path = self._current_file
            thumb_path = self._current_thumb
            trig = self._trigger_type
            dur = round(max(0.5, time.monotonic() - self._started_at), 1)

            self._proc = None
            self._recording = False
            self._manual = False
            self._current_file = None
            self._current_thumb = None

        # Finalize FFmpeg outside lock so capture thread never blocks
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.flush()
                    proc.stdin.close()
                proc.wait(timeout=8.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

        if out_path and out_path.exists() and out_path.stat().st_size > 1024:
            meta = {
                "filename": out_path.name,
                "thumb_path": thumb_path.name if (thumb_path and thumb_path.exists()) else "",
                "media_type": "video",
                "trigger_type": trig,
                "duration_sec": dur,
                "size_bytes": out_path.stat().st_size,
            }
            logger.info("Finalized clip %s (%.1fs, %d bytes)", out_path.name, dur, meta["size_bytes"])
            if self.on_clip_saved:
                try:
                    self.on_clip_saved(meta)
                except Exception as exc:
                    logger.warning("on_clip_saved error: %s", exc)
            return meta
        else:
            # Remove empty/corrupt file
            if out_path and out_path.exists():
                try:
                    out_path.unlink()
                except Exception:
                    pass
            return None

    def save_snapshot(self, frame: np.ndarray, trigger_type: str = "SNAPSHOT") -> dict[str, Any]:
        settings.ensure_dirs()
        ts = datetime.now(WIB).strftime("%Y%m%d_%H%M%S")
        fname = f"snap_{ts}.jpg"
        snap_path = settings.SNAPSHOTS_DIR / fname
        thumb_name = f"thumb_{fname}"
        thumb_path = settings.THUMBS_DIR / thumb_name

        cv2.imwrite(str(snap_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        th = cv2.resize(frame, (480, 270), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(thumb_path), th, [int(cv2.IMWRITE_JPEG_QUALITY), 82])

        return {
            "filename": fname,
            "thumb_path": thumb_name,
            "media_type": "snapshot",
            "trigger_type": trigger_type,
            "duration_sec": 0.0,
            "size_bytes": snap_path.stat().st_size if snap_path.exists() else 0,
            "full_path": str(snap_path),
        }


recorder = SentinelRecorder()
