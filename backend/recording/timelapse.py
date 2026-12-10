from __future__ import annotations

import asyncio
import logging
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Coroutine

import cv2

from backend.config import settings
from backend.database import db

logger = logging.getLogger("nova.recording.timelapse")
WIB = timezone(timedelta(hours=settings.TIMEZONE_OFFSET_HOURS))


class DailyTimelapseManager:
    """
    Captures 1 lightweight JPEG every N seconds (default 120s) while camera is LIVE
    and compiles a daily H.264 MP4 timelapse at 23:55 WIB (or on-demand).
    """

    def __init__(self) -> None:
        self.frames_dir: Path = settings.DATA_DIR / "timelapse_frames"
        self.last_built_date: str = ""
        self.building: bool = False

    def _ensure_dir(self) -> None:
        self.frames_dir.mkdir(parents=True, exist_ok=True)

    def frame_count(self) -> int:
        if not self.frames_dir.exists():
            return 0
        return len(list(self.frames_dir.glob("tl_*.jpg")))

    def capture_frame(self, frame) -> bool:
        if frame is None:
            return False
        self._ensure_dir()
        ts = datetime.now(WIB).strftime("%Y%m%d_%H%M%S")
        out = self.frames_dir / f"tl_{ts}.jpg"
        small = cv2.resize(frame, (960, 540), interpolation=cv2.INTER_AREA)
        return bool(cv2.imwrite(str(out), small, [int(cv2.IMWRITE_JPEG_QUALITY), 80]))

    def build_timelapse_sync(self, fps: int = 12) -> dict[str, Any] | None:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg or self.building:
            return None
        self._ensure_dir()
        frames = sorted(self.frames_dir.glob("tl_*.jpg"))
        if len(frames) < 2:
            return None

        self.building = True
        try:
            settings.ensure_dirs()
            ts = datetime.now(WIB).strftime("%Y%m%d_%H%M%S")
            fname = f"timelapse_{ts}.mp4"
            out_path = settings.RECORDINGS_DIR / fname
            thumb_name = f"thumb_timelapse_{ts}.jpg"
            thumb_path = settings.THUMBS_DIR / thumb_name

            # Copy middle frame as thumbnail
            mid = frames[len(frames) // 2]
            shutil.copy2(mid, thumb_path)

            # Build ffmpeg concat list
            list_file = self.frames_dir / "concat.txt"
            dur_per_frame = round(1.0 / max(4, fps), 4)
            with open(list_file, "w", encoding="utf-8") as f:
                for p in frames:
                    safe = str(p).replace("\\", "/").replace("'", "'\\''")
                    f.write(f"file '{safe}'\n")
                    f.write(f"duration {dur_per_frame}\n")
                # Repeat last frame per ffmpeg concat demuxer requirement
                last_safe = str(frames[-1]).replace("\\", "/").replace("'", "'\\''")
                f.write(f"file '{last_safe}'\n")

            cmd = [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "25",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if res.returncode != 0 or not out_path.exists() or out_path.stat().st_size < 1024:
                logger.warning("Timelapse FFmpeg failed: %s", res.stderr[:200])
                return None

            duration_sec = round(len(frames) / max(4, fps), 1)
            meta = {
                "filename": fname,
                "thumb_path": thumb_name,
                "media_type": "video",
                "trigger_type": "TIMELAPSE",
                "duration_sec": duration_sec,
                "size_bytes": out_path.stat().st_size,
                "frames": len(frames),
            }

            # Clean used frames
            for p in frames:
                try:
                    p.unlink()
                except OSError:
                    pass
            try:
                list_file.unlink()
            except OSError:
                pass

            self.last_built_date = datetime.now(WIB).strftime("%Y-%m-%d")
            logger.info("Built daily timelapse %s (%d frames, %.1fs)", fname, len(frames), duration_sec)
            return meta
        finally:
            self.building = False

    async def worker_loop(
        self,
        get_live_frame: Callable[[], Any],
        on_timelapse_saved: Callable[[dict[str, Any]], Coroutine[Any, Any, None]],
    ) -> None:
        while True:
            try:
                enabled = bool(await db.get_setting("timelapse_enabled", True))
                interval = max(15, int(await db.get_setting("timelapse_interval_sec", 120)))
                if enabled:
                    frame = get_live_frame()
                    if frame is not None:
                        await asyncio.to_thread(self.capture_frame, frame)

                    now = datetime.now(WIB)
                    today = now.strftime("%Y-%m-%d")
                    if now.hour == 23 and now.minute >= 55 and self.last_built_date != today:
                        meta = await asyncio.to_thread(self.build_timelapse_sync)
                        if meta:
                            await on_timelapse_saved(meta)
                await asyncio.sleep(interval if enabled else 60)
            except Exception as exc:
                logger.debug("Timelapse loop error: %s", exc)
                await asyncio.sleep(60)


timelapse_manager = DailyTimelapseManager()
