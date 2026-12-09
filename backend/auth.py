from __future__ import annotations

import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, Request, Response, WebSocket, status

from backend.config import settings
from backend.database import db

ph = PasswordHasher()

# In-memory IP rate limiter: ip -> {"fails": int, "locked_until": float}
_login_attempts: dict[str, dict[str, Any]] = {}


def get_client_ip(request: Request | WebSocket) -> str:
    cf_ip = request.headers.get("cf-connecting-ip")
    if cf_ip:
        return cf_ip.strip()
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


async def ensure_admin_password_initialized() -> None:
    existing = await db.get_setting("admin_password_hash")
    if not existing:
        hashed = ph.hash(settings.ADMIN_INITIAL_PASSWORD)
        await db.set_setting("admin_password_hash", hashed)


def check_rate_limit(ip: str) -> None:
    entry = _login_attempts.get(ip)
    if not entry:
        return
    locked_until = entry.get("locked_until", 0.0)
    now = time.time()
    if locked_until > now:
        remaining = int(locked_until - now)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed attempts. Locked for {remaining}s.",
        )
    if locked_until and locked_until <= now:
        _login_attempts.pop(ip, None)


def record_login_failure(ip: str) -> int:
    entry = _login_attempts.setdefault(ip, {"fails": 0, "locked_until": 0.0})
    entry["fails"] += 1
    if entry["fails"] >= settings.LOGIN_MAX_ATTEMPTS:
        entry["locked_until"] = time.time() + settings.LOGIN_LOCKOUT_SECONDS
    return max(0, settings.LOGIN_MAX_ATTEMPTS - entry["fails"])


def clear_login_failures(ip: str) -> None:
    _login_attempts.pop(ip, None)


async def verify_password(password: str) -> bool:
    stored = await db.get_setting("admin_password_hash")
    if not stored:
        await ensure_admin_password_initialized()
        stored = await db.get_setting("admin_password_hash")
    try:
        return ph.verify(stored, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


async def update_password(new_password: str) -> None:
    hashed = ph.hash(new_password)
    await db.set_setting("admin_password_hash", hashed)


def create_session_token(subject: str = "operator") -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.SESSION_TTL_HOURS)).timestamp()),
        "jti": secrets.token_hex(12),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def decode_session_token(token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
    except Exception:
        return None


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.COOKIE_NAME,
        value=token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="strict",
        max_age=settings.SESSION_TTL_HOURS * 3600,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=settings.COOKIE_NAME, path="/")


def _valid_api_key(request: Request) -> bool:
    provided = request.headers.get("x-api-key", "")
    if not provided or not settings.API_KEY:
        return False
    return secrets.compare_digest(provided, settings.API_KEY)


async def require_auth(request: Request) -> dict[str, Any]:
    """Allow authenticated JWT cookie OR valid X-API-Key header."""
    if _valid_api_key(request):
        return {"sub": "api-key", "auth_type": "api_key"}
    token = request.cookies.get(settings.COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    payload = decode_session_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
        )
    payload["auth_type"] = "cookie"
    return payload


async def require_ws_auth(websocket: WebSocket) -> dict[str, Any] | None:
    api_key = websocket.headers.get("x-api-key", "")
    if api_key and settings.API_KEY and secrets.compare_digest(api_key, settings.API_KEY):
        return {"sub": "api-key", "auth_type": "api_key"}
    token = websocket.cookies.get(settings.COOKIE_NAME)
    if not token:
        return None
    return decode_session_token(token)


def require_sensor_key(request: Request) -> None:
    provided = request.headers.get("x-sensor-key", "")
    if not provided or not secrets.compare_digest(provided, settings.SENSOR_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid sensor key",
        )
