"""API 依赖：状态注入 / 数据库会话 / 认证与 RBAC / 分页。"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Generator

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from phonepilot.core import AppError
from phonepilot.models import ApiKey, User

# ---------------- 应用状态 ----------------


def get_state(request: Request):
    return request.app.state


def get_db(request: Request) -> Generator[Session, None, None]:
    db: Session = request.app.state.sessionmaker()
    try:
        yield db
    finally:
        db.close()


# ---------------- 认证 ----------------
SESSION_COOKIE = "pp_session"


def _find_user_by_token(db: Session, token: str, secret: str) -> User | None:
    from phonepilot.security import api_key_hash, parse_session_token

    # 1) 会话令牌
    uid = parse_session_token(token, secret)
    if uid:
        return db.query(User).filter(User.id == uid, User.is_active.is_(True)).first()
    # 2) API Key
    if token.startswith("ppk_"):
        row = (
            db.query(ApiKey)
            .filter(ApiKey.key_hash == api_key_hash(token), ApiKey.revoked.is_(False))
            .first()
        )
        if row is None:
            return None
        from phonepilot.core import utcnow

        if row.expires_at and row.expires_at < utcnow():
            return None
        user = db.query(User).filter(User.id == row.user_id, User.is_active.is_(True)).first()
        if user is not None:
            row.last_used_at = utcnow()
            db.add(row)
            db.commit()
        return user
    return None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    auth = request.headers.get("Authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not token:
        token = request.cookies.get(SESSION_COOKIE, "")
    if not token:
        raise AppError("UNAUTHORIZED", "未登录或缺少 API 凭证", 401)
    user = _find_user_by_token(db, token, request.app.state.env_settings.secret_key)
    if user is None:
        raise AppError("UNAUTHORIZED", "凭证无效或已过期", 401)
    return user


ROLE_ORDER = {"viewer": 1, "operator": 2, "admin": 3}


def require_role(minimum: str):
    def checker(user: User = Depends(get_current_user)) -> User:
        if ROLE_ORDER.get(user.role, 0) < ROLE_ORDER[minimum]:
            raise AppError("FORBIDDEN", f"需要 {minimum} 及以上权限（当前 {user.role}）", 403)
        return user

    return checker


# ---------------- 分页 ----------------


def page_params(
    limit: int = Query(20, ge=1, le=200, description="每页数量"),
    cursor: int | None = Query(None, ge=1, description="上一页最后一条 id"),
):
    return limit, cursor


def result_page(items: list, limit: int) -> dict:
    next_cursor = items[-1].get("id") if items and len(items) >= limit else None
    return {"items": items, "next_cursor": next_cursor}


# ---------------- 限流（内存滑动窗口） ----------------
class RateLimiter:
    def __init__(self, limit_per_minute: int = 240):
        self.limit = limit_per_minute
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        dq = self.hits[key]
        while dq and now - dq[0] > 60:
            dq.popleft()
        if len(dq) >= self.limit:
            raise AppError("RATE_LIMITED", "请求过于频繁，请稍后再试", 429)
        dq.append(now)
