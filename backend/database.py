from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

import aiosqlite

from backend.config import settings

WIB = timezone(timedelta(hours=settings.TIMEZONE_OFFSET_HOURS))


def now_iso() -> str:
    return datetime.now(WIB).isoformat(timespec="seconds")


def now_display() -> str:
    return datetime.now(WIB).strftime(f"%Y-%m-%d %H:%M:%S {settings.TIMEZONE_LABEL}")


DEFAULT_SETTINGS: dict[str, Any] = {
    "mode": "ARMED",
    "camera_enabled": True,
    "auto_connect": True,
    "preferred_camera": "",
    "preferred_device": "",
    "resolution": settings.DEFAULT_RESOLUTION,
    "fps": settings.DEFAULT_FPS,
    "night_boost": "auto",  # off | on | auto
    "mirror": False,
    "roi_box": {"x": 0.18, "y": 0.12, "w": 0.64, "h": 0.78},
    "door_box": {"x": 0.25, "y": 0.15, "w": 0.14, "h": 0.70},
    "tripwire": {"x1": 0.22, "y1": 0.55, "x2": 0.78, "y2": 0.55, "direction": "OUTSIDE_TO_INSIDE"},
    "motion_sensitivity": 0.5,
    "ai_confidence": 0.55,
    "door_threshold": 0.18,
    "alert_cooldown_sec": 45,
    "n8n_webhook_url": settings.N8N_WEBHOOK_URL,
    "max_storage_gb": settings.MAX_STORAGE_GB,
    "retention_days": settings.RETENTION_DAYS,
    "notify_on_login": False,
    "light_tracking_enabled": True,
    "presence_enabled": False,
    "presence_ip": "",
    "presence_away_min": 5,
    "timelapse_enabled": True,
    "timelapse_interval_sec": 120,
    "rtsp_cameras": [],
}


class Database:
    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path or str(settings.DB_PATH)
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        settings.ensure_dirs()
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.execute("PRAGMA foreign_keys=ON;")
        await self._init_schema()
        await self._seed_defaults()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected")
        return self._conn

    async def _init_schema(self) -> None:
        await self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS clips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                thumb_path TEXT DEFAULT '',
                media_type TEXT NOT NULL DEFAULT 'video',
                trigger_type TEXT NOT NULL DEFAULT 'MANUAL',
                duration_sec REAL NOT NULL DEFAULT 0.0,
                size_bytes INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL,
                label TEXT NOT NULL,
                confidence REAL DEFAULT NULL,
                direction TEXT DEFAULT NULL,
                clip_id INTEGER DEFAULT NULL,
                snapshot_path TEXT DEFAULT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (clip_id) REFERENCES clips(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                ip_address TEXT NOT NULL,
                user_agent TEXT NOT NULL DEFAULT '',
                detail TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_events_created ON events(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_clips_created ON clips(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);
            """
        )
        await self.conn.commit()

    async def _seed_defaults(self) -> None:
        now = now_iso()
        for key, val in DEFAULT_SETTINGS.items():
            cur = await self.conn.execute("SELECT 1 FROM settings WHERE key = ?", (key,))
            row = await cur.fetchone()
            if row is None:
                await self.conn.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (key, json.dumps(val), now),
                )
        await self.conn.commit()

    async def get_setting(self, key: str, default: Any = None) -> Any:
        cur = await self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = await cur.fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except Exception:
            return row["value"]

    async def set_setting(self, key: str, value: Any) -> None:
        await self.conn.execute(
            """
            INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, json.dumps(value), now_iso()),
        )
        await self.conn.commit()

    async def get_all_settings(self) -> dict[str, Any]:
        cur = await self.conn.execute("SELECT key, value FROM settings")
        rows = await cur.fetchall()
        result: dict[str, Any] = {}
        for r in rows:
            if r["key"] == "admin_password_hash":
                continue
            try:
                result[r["key"]] = json.loads(r["value"])
            except Exception:
                result[r["key"]] = r["value"]
        return result

    async def add_event(
        self,
        event_type: str,
        label: str,
        confidence: float | None = None,
        direction: str | None = None,
        clip_id: int | None = None,
        snapshot_path: str | None = None,
    ) -> dict[str, Any]:
        created_at = now_iso()
        cur = await self.conn.execute(
            """
            INSERT INTO events (type, label, confidence, direction, clip_id, snapshot_path, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (event_type, label, confidence, direction, clip_id, snapshot_path, created_at),
        )
        await self.conn.commit()
        return {
            "id": cur.lastrowid,
            "type": event_type,
            "label": label,
            "confidence": confidence,
            "direction": direction,
            "clip_id": clip_id,
            "snapshot_path": snapshot_path,
            "created_at": created_at,
        }

    async def list_events(self, limit: int = 30) -> list[dict[str, Any]]:
        cur = await self.conn.execute(
            "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def count_events_today(self) -> int:
        today_prefix = datetime.now(WIB).strftime("%Y-%m-%d")
        cur = await self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM events WHERE created_at LIKE ?",
            (f"{today_prefix}%",),
        )
        row = await cur.fetchone()
        return int(row["cnt"]) if row else 0

    async def add_clip(
        self,
        filename: str,
        thumb_path: str,
        media_type: str,
        trigger_type: str,
        duration_sec: float,
        size_bytes: int,
    ) -> dict[str, Any]:
        created_at = now_iso()
        cur = await self.conn.execute(
            """
            INSERT INTO clips (filename, thumb_path, media_type, trigger_type, duration_sec, size_bytes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (filename, thumb_path, media_type, trigger_type, duration_sec, size_bytes, created_at),
        )
        await self.conn.commit()
        return {
            "id": cur.lastrowid,
            "filename": filename,
            "thumb_path": thumb_path,
            "media_type": media_type,
            "trigger_type": trigger_type,
            "duration_sec": duration_sec,
            "size_bytes": size_bytes,
            "created_at": created_at,
        }

    async def list_clips(
        self,
        trigger_filter: str | None = None,
        date_prefix: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if trigger_filter and trigger_filter.upper() != "ALL":
            tf = trigger_filter.upper()
            if tf == "SNAPSHOT":
                clauses.append("media_type = 'snapshot'")
            else:
                clauses.append("trigger_type = ?")
                params.append(tf)
        if date_prefix:
            clauses.append("created_at LIKE ?")
            params.append(f"{date_prefix}%")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        cur = await self.conn.execute(
            f"SELECT * FROM clips {where} ORDER BY id DESC LIMIT ?", tuple(params)
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def get_clip(self, clip_id: int) -> dict[str, Any] | None:
        cur = await self.conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,))
        row = await cur.fetchone()
        return dict(row) if row else None

    async def delete_clip(self, clip_id: int) -> dict[str, Any] | None:
        clip = await self.get_clip(clip_id)
        if clip is None:
            return None
        await self.conn.execute("DELETE FROM clips WHERE id = ?", (clip_id,))
        await self.conn.commit()
        return clip

    async def list_oldest_clips(self) -> list[dict[str, Any]]:
        cur = await self.conn.execute("SELECT * FROM clips ORDER BY id ASC")
        rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def add_audit_log(
        self, action: str, ip_address: str, user_agent: str = "", detail: str = ""
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO audit_logs (action, ip_address, user_agent, detail, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (action, ip_address, user_agent[:240], detail[:300], now_iso()),
        )
        await self.conn.commit()

    async def list_audit_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        cur = await self.conn.execute(
            "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


db = Database()
