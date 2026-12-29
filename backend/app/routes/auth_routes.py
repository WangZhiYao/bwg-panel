from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import auth, models
from app.state import AppState, get_state, require_auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginBody(BaseModel):
    password: str


@router.post("/login")
async def login(body: LoginBody, request: Request, state: AppState = Depends(get_state)):
    if state.auth_disabled:
        return {"ok": True}
    # 生产经 Caddy 反代：FORWARDED_ALLOW_IPS 信任网关后，request.client.host 已是真实客户端 IP
    # （uvicorn 从 X-Forwarded-For 最右侧取首个非受信跳，客户端伪造头部无效）
    ip = request.client.host if request.client else "unknown"
    if state.login_limiter.blocked(ip):
        raise HTTPException(429, detail={"error": "rate_limited", "message": "尝试过于频繁，请 1 分钟后再试"})
    stored = models.get_setting(state.db, "admin_password_hash")
    if not stored or not auth.verify_password(body.password, stored):
        state.login_limiter.record(ip)
        raise HTTPException(401, detail={"error": "bad_credentials", "message": "密码错误"})
    resp = JSONResponse({"ok": True})
    # 反代 HTTPS 自动识别（Caddy/Nginx 默认传 X-Forwarded-Proto）；
    # 无需额外配置 COOKIE_SECURE，直连 HTTP 时仍保持可用。
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    is_https = state.cookie_secure or forwarded_proto == "https" or request.url.scheme == "https"
    resp.set_cookie(
        auth.SESSION_COOKIE, state.sessions.issue(),
        max_age=auth.SESSION_TTL, httponly=True, samesite="lax",
        secure=is_https,
    )
    return resp


@router.post("/logout")
async def logout(request: Request, state: AppState = Depends(get_state)):
    resp = JSONResponse({"ok": True})
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    is_https = state.cookie_secure or forwarded_proto == "https" or request.url.scheme == "https"
    resp.delete_cookie(
        auth.SESSION_COOKIE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=is_https,
    )
    return resp


@router.get("/me", dependencies=[Depends(require_auth)])
async def me(state: AppState = Depends(get_state)):
    return {"user": "admin", "auth_disabled": state.auth_disabled}
