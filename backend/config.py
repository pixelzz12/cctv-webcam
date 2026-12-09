from __future__ import annotations

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


class Settings:
    APP_NAME: str = "NOVA Sentinel"
    APP_VERSION: str = "1.0.0"
    HOST: str = os.getenv("SENTINEL_HOST", "0.0.0.0")
    PORT: int = int(os.getenv("SENTINEL_PORT", "8090"))

    # Storage paths
    DATA_DIR: Path = Path(os.getenv("SENTINEL_DATA_DIR", str(BASE_DIR / "data")))
    RECORDINGS_DIR: Path = Path(os.getenv("SENTINEL_RECORDINGS_DIR", str(BASE_DIR / "recordings")))
    SNAPSHOTS_DIR: Path = RECORDINGS_DIR / "snapshots"
    THUMBS_DIR: Path = RECORDINGS_DIR / "thumbs"
    MODELS_DIR: Path = DATA_DIR / "models"
    DB_PATH: Path = DATA_DIR / "sentinel.db"
    FRONTEND_DIST: Path = BASE_DIR / "frontend" / "dist"

    # Security & Auth
    JWT_SECRET: str = os.getenv("SENTINEL_JWT_SECRET", "")
    ADMIN_INITIAL_PASSWORD: str = os.getenv("SENTINEL_ADMIN_PASSWORD", "sentinel2026")
    API_KEY: str = os.getenv("SENTINEL_API_KEY", "nova-sentinel-api-key-change-me")
    SENSOR_KEY: str = os.getenv("SENTINEL_SENSOR_KEY", "nova-sentinel-sensor-key-change-me")
    COOKIE_NAME: str = "nova_sentinel_session"
    COOKIE_SECURE: bool = _env_bool("SENTINEL_COOKIE_SECURE", False)
    SESSION_TTL_HOURS: int = int(os.getenv("SENTINEL_SESSION_TTL_HOURS", "24"))
    LOGIN_MAX_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_SECONDS: int = 900  # 15 minutes

    # Camera & Vision defaults
    DEFAULT_RESOLUTION: str = os.getenv("SENTINEL_RESOLUTION", "1280x720")
    DEFAULT_FPS: int = int(os.getenv("SENTINEL_FPS", "15"))
    PRE_EVENT_SECONDS: int = int(os.getenv("SENTINEL_PRE_EVENT_SECONDS", "4"))
    POST_EVENT_SECONDS: int = int(os.getenv("SENTINEL_POST_EVENT_SECONDS", "8"))
    MAX_CLIP_SECONDS: int = int(os.getenv("SENTINEL_MAX_CLIP_SECONDS", "60"))
    DISCOVERY_INTERVAL_SEC: float = float(os.getenv("SENTINEL_DISCOVERY_INTERVAL", "2.5"))

    # Retention defaults
    MAX_STORAGE_GB: float = float(os.getenv("SENTINEL_MAX_STORAGE_GB", "15.0"))
    RETENTION_DAYS: int = int(os.getenv("SENTINEL_RETENTION_DAYS", "7"))

    # Integrations
    N8N_WEBHOOK_URL: str = os.getenv("N8N_WEBHOOK_URL", "")
    YOLO_MODEL_PATH: Path = MODELS_DIR / "yolov8n.onnx"
    AUTO_DOWNLOAD_YOLO: bool = _env_bool("SENTINEL_AUTO_DOWNLOAD_YOLO", True)

    # Timezone display offset (WIB = UTC+7)
    TIMEZONE_LABEL: str = os.getenv("SENTINEL_TZ_LABEL", "WIB")
    TIMEZONE_OFFSET_HOURS: int = int(os.getenv("SENTINEL_TZ_OFFSET_HOURS", "7"))

    def ensure_dirs(self) -> None:
        for d in (
            self.DATA_DIR,
            self.RECORDINGS_DIR,
            self.SNAPSHOTS_DIR,
            self.THUMBS_DIR,
            self.MODELS_DIR,
        ):
            d.mkdir(parents=True, exist_ok=True)
        # Persist generated JWT secret if not provided via env
        if not self.JWT_SECRET:
            secret_file = self.DATA_DIR / ".jwt_secret"
            if secret_file.exists():
                self.JWT_SECRET = secret_file.read_text(encoding="utf-8").strip()
            else:
                self.JWT_SECRET = secrets.token_urlsafe(48)
                secret_file.write_text(self.JWT_SECRET, encoding="utf-8")


settings = Settings()
