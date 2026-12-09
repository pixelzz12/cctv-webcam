from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from backend.auth import (
    check_rate_limit,
    clear_login_failures,
    clear_session_cookie,
    create_session_token,
    get_client_ip,
    record_login_failure,
    require_auth,
    set_session_cookie,
    update_password,
    verify_password,
)
from backend.database import db
from backend.integrations.n8n_notifier import n8n_notifier

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=4, max_length=128)


@router.post("/login")
async def login(body: LoginRequest, request: Request, response: Response):
    ip = get_client_ip(request)
    ua = request.headers.get("user-agent", "")
    check_rate_limit(ip)

    if not await verify_password(body.password):
        remaining = record_login_failure(ip)
        await db.add_audit_log("LOGIN_FAILED", ip, ua, f"Invalid PIN/password ({remaining} attempts left)")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid PIN/password. {remaining} attempts remaining.",
        )

    clear_login_failures(ip)
    token = create_session_token("operator")
    set_session_cookie(response, token)
    await db.add_audit_log("LOGIN_SUCCESS", ip, ua, "Operator authenticated")

    if await db.get_setting("notify_on_login", False):
        await n8n_notifier.send_alert(
            "LOGIN_SUCCESS",
            f"Operator logged in from {ip}",
            force=True,
        )

    return {"authenticated": True, "user": "operator"}


@router.post("/logout")
async def logout(request: Request, response: Response, user=Depends(require_auth)):
    ip = get_client_ip(request)
    ua = request.headers.get("user-agent", "")
    clear_session_cookie(response)
    await db.add_audit_log("LOGOUT", ip, ua, "Operator signed out")
    return {"authenticated": False}


@router.get("/me")
async def me(user=Depends(require_auth)):
    return {"authenticated": True, "user": user.get("sub", "operator"), "auth_type": user.get("auth_type")}


@router.post("/password")
async def change_password(body: ChangePasswordRequest, request: Request, user=Depends(require_auth)):
    ip = get_client_ip(request)
    ua = request.headers.get("user-agent", "")
    if not await verify_password(body.current_password):
        await db.add_audit_log("PASSWORD_CHANGE_FAILED", ip, ua, "Current password mismatch")
        raise HTTPException(status_code=400, detail="Current PIN/password is incorrect")
    await update_password(body.new_password)
    await db.add_audit_log("PASSWORD_CHANGED", ip, ua, "Operator updated PIN/password")
    return {"status": "ok"}
