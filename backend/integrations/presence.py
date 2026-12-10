from __future__ import annotations

import asyncio
import logging
import platform
import subprocess
import time
from typing import Any, Callable, Coroutine

from backend.database import db

logger = logging.getLogger("nova.integrations.presence")


def _ping_host(ip: str) -> bool:
    ip = ip.strip()
    if not ip:
        return False
    is_win = platform.system().lower() == "windows"
    cmd = ["ping", "-n", "1", "-w", "1000", ip] if is_win else ["ping", "-c", "1", "-W", "1", ip]
    try:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3.0)
        return res.returncode == 0
    except Exception:
        return False


class PresenceAutoArmer:
    """
    Lightweight WiFi Phone Presence Auto-Armer.
    Pings owner's phone LAN IP every 30s:
    - Reachable -> HOME -> auto DISARMED (when transitioning from AWAY)
    - Unreachable for >= away_minutes -> AWAY -> auto ARMED
    """

    def __init__(self) -> None:
        self.status: str = "DISABLED"  # DISABLED | HOME | AWAY | UNKNOWN
        self.last_seen_ts: float = 0.0
        self.last_check_ts: float = 0.0
        self.target_ip: str = ""

    def get_status(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "target_ip": self.target_ip,
            "last_seen_ago_sec": int(time.monotonic() - self.last_seen_ts) if self.last_seen_ts else None,
        }

    async def loop(
        self,
        on_mode_change: Callable[[str, str], Coroutine[Any, Any, None]],
    ) -> None:
        while True:
            try:
                enabled = bool(await db.get_setting("presence_enabled", False))
                target_ip = str(await db.get_setting("presence_ip", "") or "").strip()
                away_min = max(1, int(await db.get_setting("presence_away_min", 5)))
                self.target_ip = target_ip

                if not enabled or not target_ip:
                    self.status = "DISABLED"
                    await asyncio.sleep(15)
                    continue

                now = time.monotonic()
                self.last_check_ts = now
                online = await asyncio.to_thread(_ping_host, target_ip)

                if online:
                    self.last_seen_ts = now
                    if self.status != "HOME":
                        prev = self.status
                        self.status = "HOME"
                        if prev == "AWAY":
                            logger.info("Owner phone (%s) returned HOME -> auto DISARMED", target_ip)
                            await on_mode_change("DISARMED", f"Owner device ({target_ip}) returned home -> Auto DISARMED")
                else:
                    if self.last_seen_ts == 0.0:
                        self.last_seen_ts = now
                    away_sec = now - self.last_seen_ts
                    if away_sec >= away_min * 60 and self.status != "AWAY":
                        self.status = "AWAY"
                        logger.info("Owner phone (%s) away for %dm -> auto ARMED", target_ip, away_min)
                        await on_mode_change("ARMED", f"Owner device ({target_ip}) away > {away_min}m -> Auto ARMED")
                    elif self.status == "DISABLED":
                        self.status = "UNKNOWN"
            except Exception as exc:
                logger.debug("Presence loop error: %s", exc)
            await asyncio.sleep(30)


presence_armer = PresenceAutoArmer()
