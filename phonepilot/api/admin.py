"""管理 API：用户 / API Key / 审计 / 统计 / Webhook。"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from phonepilot.api.deps import get_current_user, get_db
from phonepilot.core import AppError, audit_log, utcnow
from phonepilot.models import ApiKey, AuditLog, Device, Run, User, Webhook
from phonepilot.schemas import ApiKeyCreate, UserCreate, UserUpdate, WebhookIn
from phonepilot.security import new_api_key

router = APIRouter(prefix="/api/v1", tags=["admin"])


def _require_admin(user: User) -> None:
    if user.role != "admin":
        raise AppError("FORBIDDEN", "需要 admin 权限", 403)


# ---------------- 用户 ----------------
@router.get("/users")
async def list_users(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _require_admin(user)
    items = db.query(User).order_by(User.id).all()
    return {"items": [
        {"id": u.id, "username": u.username, "role": u.role, "is_active": u.is_active,
         "last_login_at": u.last_login_at.isoformat() + "Z" if u.last_login_at else None}
        for u in items
    ]}


@router.post("/users", status_code=201)
async def create_user(body: UserCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _require_admin(user)
    if db.query(User).filter(User.username == body.username).count():
        raise AppError("USERNAME_TAKEN", "用户名已存在", 409)
    from phonepilot.security import hash_password

    u = User(username=body.username, password_hash=hash_password(body.password), role=body.role)
    db.add(u)
    db.commit()
    audit_log(db, user.id, user.username, "user.create", "user", u.id, {"role": body.role})
    return {"id": u.id, "username": u.username, "role": u.role}


@router.patch("/users/{user_id}")
async def update_user(
    user_id: int, body: UserUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    _require_admin(user)
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise AppError("NOT_FOUND", "用户不存在", 404)
    if body.role is not None:
        target.role = body.role
    if body.is_active is not None:
        target.is_active = body.is_active
    if body.password:
        from phonepilot.security import hash_password

        target.password_hash = hash_password(body.password)
    db.commit()
    audit_log(db, user.id, user.username, "user.update", "user", user_id, body.model_dump(exclude={"password"}))
    return {"ok": True}


@router.delete("/users/{user_id}")
async def delete_user(user_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _require_admin(user)
    if user_id == user.id:
        raise AppError("BAD_REQUEST", "不能删除当前登录用户", 400)
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise AppError("NOT_FOUND", "用户不存在", 404)
    db.delete(target)
    db.commit()
    audit_log(db, user.id, user.username, "user.delete", "user", user_id)
    return {"ok": True}


# ---------------- API Key ----------------
@router.get("/api-keys")
async def list_api_keys(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    items = db.query(ApiKey).order_by(ApiKey.id.desc()).all()
    return {"items": [
        {"id": k.id, "name": k.name, "key_prefix": k.key_prefix, "scopes": k.scopes,
         "revoked": k.revoked, "last_used_at": k.last_login_at if False else (
             k.last_used_at.isoformat() + "Z" if k.last_used_at else None),
         "expires_at": k.expires_at.isoformat() + "Z" if k.expires_at else None}
        for k in items
    ]}


@router.post("/api-keys", status_code=201)
async def create_api_key(body: ApiKeyCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    raw, digest, prefix = new_api_key()
    expires_at = None
    if body.expires_days:
        expires_at = utcnow() + timedelta(days=body.expires_days)
    key = ApiKey(
        user_id=user.id, name=body.name, key_hash=digest, key_prefix=prefix,
        scopes=body.scopes[:256], expires_at=expires_at,
    )
    db.add(key)
    db.commit()
    audit_log(db, user.id, user.username, "apikey.create", "api_key", key.id, {"name": body.name})
    # 明文只返回一次
    return {"id": key.id, "name": key.name, "key": raw, "key_prefix": prefix, "scopes": key.scopes}


@router.delete("/api-keys/{key_id}")
async def revoke_api_key(key_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    k = db.query(ApiKey).filter(ApiKey.id == key_id).first()
    if k is None:
        raise AppError("NOT_FOUND", "API Key 不存在", 404)
    k.revoked = True
    db.commit()
    audit_log(db, user.id, user.username, "apikey.revoke", "api_key", key_id)
    return {"ok": True}


# ---------------- 审计 ----------------
@router.get("/audit-logs")
async def list_audit_logs(
    action: str = "", limit: int = 50, cursor: int | None = None,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action == action)
    if cursor:
        q = q.filter(AuditLog.id < cursor)
    items = q.order_by(AuditLog.id.desc()).limit(max(1, min(limit, 200))).all()
    next_cursor = items[-1].id if items and len(items) >= limit else None
    return {
        "items": [
            {"id": a.id, "user_id": a.user_id, "username": a.username, "action": a.action,
             "target_type": a.target_type, "target_id": a.target_id, "detail": a.detail,
             "ip": a.ip,
             "created_at": a.created_at.isoformat() + "Z" if a.created_at else None}
            for a in items
        ],
        "next_cursor": next_cursor,
    }


# ---------------- 统计 ----------------
@router.get("/stats/summary")
async def stats_summary(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    from datetime import datetime

    from phonepilot.core import utcnow as _now

    today = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    devices_total = db.query(Device).count()
    devices_online = db.query(Device).filter(Device.status == "online").count()
    running = db.query(Run).filter(Run.status.in_(("queued", "running", "waiting_approval", "paused", "waiting_children"))).count()
    today_runs = db.query(Run).filter(Run.created_at >= today).count()
    week_ago = _now() - timedelta(days=7)
    week_runs = db.query(Run).filter(Run.created_at >= week_ago).all()
    ok = sum(1 for r in week_runs if r.status == "succeeded")
    success_rate = round(ok / len(week_runs), 4) if week_runs else None
    today_all = db.query(Run).filter(Run.created_at >= today).all()
    cost_today = round(sum(r.cost or 0 for r in today_all), 6)
    tokens_today = sum(r.tokens or 0 for r in today_all)
    from phonepilot.models import Approval

    pending_approvals = db.query(Approval).filter(Approval.status == "pending").count()
    recent_failures = (
        db.query(Run).filter(Run.status.in_(("failed", "timeout")))
        .order_by(Run.id.desc()).limit(5).all()
    )
    _ = datetime
    return {
        "devices": {"total": devices_total, "online": devices_online},
        "runs": {"active": running, "today": today_runs, "success_rate_7d": success_rate},
        "cost": {"today": cost_today, "tokens_today": tokens_today},
        "approvals_pending": pending_approvals,
        "recent_failures": [
            {"id": r.id, "task_id": r.task_id, "error_code": r.error_code,
             "error_message": r.error_message[:120]}
            for r in recent_failures
        ],
    }


# ---------------- Webhook ----------------
@router.get("/webhooks")
async def list_webhooks(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    items = db.query(Webhook).order_by(Webhook.id.desc()).all()
    return {"items": [
        {"id": w.id, "name": w.name, "url": w.url, "events": w.events or [], "enabled": w.enabled,
         "secret_set": bool(w.secret),
         "last_sent_at": w.last_sent_at.isoformat() + "Z" if w.last_sent_at else None,
         "last_status": w.last_status}
        for w in items
    ]}


@router.post("/webhooks", status_code=201)
async def create_webhook(body: WebhookIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _require_admin(user)
    w = Webhook(name=body.name, url=body.url, secret=body.secret, events=body.events, enabled=body.enabled)
    db.add(w)
    db.commit()
    audit_log(db, user.id, user.username, "webhook.create", "webhook", w.id, {"url": body.url})
    return {"id": w.id, "name": w.name, "url": w.url}


@router.post("/webhooks/{webhook_id}/test")
async def test_webhook(webhook_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    from phonepilot.integrations.webhooks import send_webhook

    w = db.query(Webhook).filter(Webhook.id == webhook_id).first()
    if w is None:
        raise AppError("NOT_FOUND", "Webhook 不存在", 404)
    ok, message = await send_webhook(w, {"event": "test", "payload": {"hello": "phonepilot"}})
    return {"ok": ok, "message": message}


@router.delete("/webhooks/{webhook_id}")
async def delete_webhook(webhook_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _require_admin(user)
    w = db.query(Webhook).filter(Webhook.id == webhook_id).first()
    if w is None:
        raise AppError("NOT_FOUND", "Webhook 不存在", 404)
    db.delete(w)
    db.commit()
    return {"ok": True}
