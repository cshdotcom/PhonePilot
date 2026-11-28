"""认证 / 首次设置 / 个人信息。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from phonepilot.api.deps import get_current_user, get_db, get_state
from phonepilot.core import AppError, audit_log, utcnow
from phonepilot.models import User
from phonepilot.schemas import LoginRequest, SetupRequest
from phonepilot.security import create_session_token, hash_password, verify_password

router = APIRouter(prefix="/api/v1", tags=["auth"])


def _user_dict(u: User) -> dict:
    return {
        "id": u.id, "username": u.username, "role": u.role, "is_active": u.is_active,
        "created_at": u.created_at.isoformat() + "Z" if u.created_at else None,
        "last_login_at": u.last_login_at.isoformat() + "Z" if u.last_login_at else None,
    }


@router.get("/setup/status")
async def setup_status(db: Session = Depends(get_db)):
    count = db.query(User).count()
    return {"needed": count == 0, "user_count": count}


@router.post("/setup", status_code=201)
async def first_setup(body: SetupRequest, db: Session = Depends(get_db)):
    if db.query(User).count() > 0:
        raise AppError("ALREADY_SETUP", "系统已完成初始化，请直接登录", 409)
    if not (any(c.isalpha() for c in body.password) and any(c.isdigit() for c in body.password)):
        raise AppError("WEAK_PASSWORD", "密码需至少 8 位，且同时包含字母和数字", 400)
    admin = User(username=body.username, password_hash=hash_password(body.password), role="admin")
    db.add(admin)
    db.commit()
    audit_log(db, admin.id, admin.username, "setup.create", "user", admin.id, {"username": admin.username})
    return {"ok": True, "message": "管理员创建成功"}


@router.post("/auth/login")
async def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    state = get_state(request)
    user = db.query(User).filter(User.username == body.username).first()
    ip = request.client.host if request.client else ""
    if user is None or not verify_password(body.password, user.password_hash):
        audit_log(db, None, body.username, "auth.login_failed", "user", None, {"ip": ip})
        raise AppError("AUTH_FAILED", "用户名或密码错误", 401)
    if not user.is_active:
        raise AppError("USER_DISABLED", "账号已禁用", 403)
    user.last_login_at = utcnow()
    db.add(user)
    db.commit()
    token = create_session_token(user.id, state.env_settings.secret_key, state.env_settings.session_ttl_hours)
    audit_log(db, user.id, user.username, "auth.login", "user", user.id, {"ip": ip})
    return {
        "token": token,
        "user": _user_dict(user),
        "expires_in": state.env_settings.session_ttl_hours * 3600,
    }


@router.post("/auth/logout")
async def logout():
    return {"ok": True}


@router.get("/auth/me")
async def me(user: User = Depends(get_current_user)):
    return _user_dict(user)
