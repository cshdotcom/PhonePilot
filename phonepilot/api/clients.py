"""客户端管理 API：注册绑定 / 列表 / 云端配置下发（单个+批量）/ 在线控制 / 同步数据 / WebSocket 网关。"""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, Query, Request, UploadFile, WebSocket
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from phonepilot.api.deps import get_current_user, get_db, get_state, require_role
from phonepilot.clientlink import registry
from phonepilot.core import AppError, audit_log
from phonepilot.models import Client, Device, User
from phonepilot.schemas import (
    ClientBatchConfigRequest,
    ClientCommandRequest,
    ClientConfigSpec,
    ClientRegisterRequest,
    ClientUpdateFields,
)

router = APIRouter(prefix="/api/v1/clients", tags=["clients"])
ws_router = APIRouter()

DEVICE_ACTIONS = {
    "list_devices", "get_props", "observe", "screenshot", "ui_dump",
    "tap", "longpress", "swipe", "type", "keyevent",
    "launch", "launch_url", "stop_app", "install", "uninstall",
    "clear_data", "grant", "shell", "foreground", "screen_locked", "ime",
    "adb_version", "connect_tcp", "pair", "set_mode", "sync_now",
}


def _get_client(db: Session, client_id: int) -> Client:
    client = db.query(Client).filter(Client.id == client_id).first()
    if client is None:
        raise AppError("CLIENT_NOT_FOUND", f"客户端 {client_id} 不存在", 404)
    return client


def _client_view(db: Session, state, client: Client) -> dict:
    online = state.client_gateway.is_online(client.uid)
    device_count = db.query(Device).filter(Device.client_uid == client.uid).count()
    return registry.client_dict(client, online=online, device_count=device_count)


# ---------------- 注册与绑定 ----------------
@router.post("/register", status_code=201)
async def register_client(
    body: ClientRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("operator")),
):
    """客户端绑定注册（使用账号登录态调用）；返回一次性明文 secret。"""
    state = get_state(request)
    client, secret = registry.register_client(db, user.id, user.username, body)
    view = registry.client_dict(client, online=state.client_gateway.is_online(client.uid))
    return {**view, "secret": secret, "hint": "secret 仅此一次返回，请妥善保存（丢失可用 rotate-secret 重置）"}


@router.get("")
async def list_clients(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    state = get_state(request)
    clients = db.query(Client).order_by(Client.id.desc()).all()
    return {"items": [_client_view(db, state, c) for c in clients]}


@router.get("/stats")
async def client_stats(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    state = get_state(request)
    clients = db.query(Client).all()
    online = sum(1 for c in clients if state.client_gateway.is_online(c.uid))
    return {"total": len(clients), "online": online}


@router.get("/{client_id}")
async def get_client(client_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    state = get_state(request)
    return _client_view(db, state, _get_client(db, client_id))


@router.patch("/{client_id}")
async def update_client(
    client_id: int, body: ClientUpdateFields, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require_role("operator")),
):
    client = _get_client(db, client_id)
    if body.name is not None:
        client.name = body.name[:128]
    if body.allow_remote_control is not None:
        client.allow_remote_control = body.allow_remote_control
    if body.allow_config_push is not None:
        client.allow_config_push = body.allow_config_push
    if body.tags is not None:
        client.tags = body.tags
    db.commit()
    audit_log(db, user.id, user.username, "clients.update", "client", client_id, body.model_dump())
    state = get_state(request)
    return _client_view(db, state, client)


@router.delete("/{client_id}")
async def delete_client(
    client_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))
):
    state = get_state(request)
    client = _get_client(db, client_id)
    await state.client_gateway.kick(client.uid, "已被管理员删除")
    db.delete(client)
    db.commit()
    audit_log(db, user.id, user.username, "clients.delete", "client", client_id)
    return {"ok": True}


# ---------------- 云端配置下发（单个 / 批量） ----------------
@router.get("/{client_id}/config")
async def get_client_config(
    client_id: int, request: Request, db: Session = Depends(get_db),
    user: User = Depends(require_role("operator")),
    reveal: bool = Query(False, description="管理员查看未遮蔽的 AI API Key"),
):
    state = get_state(request)
    client = _get_client(db, client_id)
    return {"config": registry.get_client_config(state.vault, client, reveal_secrets=reveal), "revision": client.config_revision}


@router.put("/{client_id}/config")
async def set_client_config(
    client_id: int, body: ClientConfigSpec, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require_role("operator")),
):
    """单个客户端配置下发（AI + 数据策略）；客户端在线则实时推送。"""
    state = get_state(request)
    client = _get_client(db, client_id)
    if not client.allow_config_push:
        raise AppError("CONFIG_PUSH_DISABLED", f"客户端 {client.name} 已被禁止配置下发", 403)
    config = registry.set_client_config(db, state.vault, client, body, user.id, user.username)
    pushed = await state.client_gateway.push_config(client) if state.client_gateway.is_online(client.uid) else False
    return {"ok": True, "revision": config["revision"], "pushed": pushed}


@router.post("/config/batch")
async def batch_set_config(
    body: ClientBatchConfigRequest, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require_role("operator")),
):
    """批量对多个客户端下发同一份配置。"""
    state = get_state(request)
    results = []
    for cid in body.client_ids:
        try:
            client = _get_client(db, cid)
            if not client.allow_config_push:
                results.append({"client_id": cid, "ok": False, "error": "CONFIG_PUSH_DISABLED"})
                continue
            config = registry.set_client_config(db, state.vault, client, body.config, user.id, user.username)
            pushed = await state.client_gateway.push_config(client) if state.client_gateway.is_online(client.uid) else False
            results.append({"client_id": cid, "ok": True, "revision": config["revision"], "pushed": pushed})
        except AppError as e:
            results.append({"client_id": cid, "ok": False, "error": e.code, "message": e.message})
    audit_log(db, user.id, user.username, "clients.batch_config", "client", None, {"count": len(body.client_ids)})
    return {"items": results, "count": len(results)}


# ---------------- 在线控制 ----------------
@router.post("/{client_id}/commands")
async def send_command(
    client_id: int, body: ClientCommandRequest, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require_role("operator")),
):
    """向在线客户端转发控制命令（设备操控 / 模式切换 / 立即同步）。"""
    state = get_state(request)
    client = _get_client(db, client_id)
    if not client.allow_remote_control:
        raise AppError("REMOTE_CONTROL_DISABLED", f"客户端 {client.name} 已禁止远程控制", 403)
    if body.action not in DEVICE_ACTIONS:
        raise AppError("UNKNOWN_ACTION", f"未知命令: {body.action}", 400)
    result = await state.client_gateway.forward(client.uid, body.action, body.args, body.timeout_seconds)
    audit_log(db, user.id, user.username, "clients.command", "client", client_id, {"action": body.action})
    return result


@router.post("/{client_id}/kick")
async def kick_client(
    client_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))
):
    state = get_state(request)
    client = _get_client(db, client_id)
    ok = await state.client_gateway.kick(client.uid, "管理员断开")
    audit_log(db, user.id, user.username, "clients.kick", "client", client_id)
    return {"ok": ok}


@router.post("/{client_id}/rotate-secret")
async def rotate_secret(
    client_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))
):
    """重置客户端绑定密钥（返回一次性明文 secret）。"""
    client = _get_client(db, client_id)
    secret = registry.new_client_secret()
    client.secret_hash = registry.client_secret_hash(secret)
    db.commit()
    audit_log(db, user.id, user.username, "clients.rotate_secret", "client", client_id)
    return {"ok": True, "secret": secret}


# ---------------- 设备与同步数据 ----------------
@router.get("/{client_id}/devices")
async def client_devices(
    client_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    client = _get_client(db, client_id)
    devices = db.query(Device).filter(Device.client_uid == client.uid).order_by(Device.id).all()
    return {"items": [
        {
            "id": d.id, "serial": d.serial, "name": d.name, "model": d.model,
            "android_version": d.android_version, "status": d.status,
            "source": d.source, "screen_size": d.screen_size,
            "last_seen_at": d.last_seen_at.isoformat() + "Z" if d.last_seen_at else None,
        }
        for d in devices
    ]}


@router.get("/{client_id}/sync-data")
async def client_sync_data(
    client_id: int, request: Request, db: Session = Depends(get_db),
    user: User = Depends(require_role("operator")),
    kind: str = Query("", description="run | task | device | event | 空为全部"),
    limit: int = Query(50, ge=1, le=200),
):
    """查看客户端同步数据（解密展示；入库前已脱敏）。"""
    state = get_state(request)
    client = _get_client(db, client_id)
    items = registry.load_sync_data(db, state.vault, client, kind=kind or None, limit=limit)
    audit_log(db, user.id, user.username, "clients.view_sync_data", "client", client_id, {"kind": kind, "count": len(items)})
    return {"items": items}


# ---------------- 远程安装的 APK 下载（签名 token） ----------------
@router.get("/files/{file_id}")
async def client_file(file_id: str, request: Request, token: str = ""):
    """带签名 token 的临时 APK 下载（短时有效，客户端安装用；无需登录态）。"""
    state = get_state(request)
    gateway = state.client_gateway
    if not gateway.verify_file_token(file_id, token):
        raise AppError("FORBIDDEN", "下载链接无效或已过期", 403)
    path = gateway.files.get(file_id)
    if not path or not os.path.isfile(path):
        raise AppError("NOT_FOUND", "文件不存在或已清理", 404)
    return FileResponse(path, filename=os.path.basename(path))


@router.post("/{client_id}/upload-apk")
async def upload_apk(
    client_id: int, file: UploadFile, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require_role("operator")),
):
    """上传 APK 到服务端（返回 file_id/token），配合 commands.install 使用。"""
    state = get_state(request)
    client = _get_client(db, client_id)
    name = os.path.basename(file.filename or "upload.apk")
    if not name.lower().endswith(".apk"):
        raise AppError("INVALID_FILE", "仅支持 .apk 文件", 400)
    os.makedirs(state.env_settings.uploads_dir, exist_ok=True)
    path = os.path.join(state.env_settings.uploads_dir, f"client{client.id}-{name}")
    with open(path, "wb") as f:
        f.write(await file.read())
    file_id, token = state.client_gateway.register_file(path)
    audit_log(db, user.id, user.username, "clients.upload_apk", "client", client_id, {"file": name})
    return {"ok": True, "file_id": file_id, "token": token}


# ---------------- WebSocket 网关 ----------------
@ws_router.websocket("/api/v1/client-link")
async def client_link(ws: WebSocket):
    """客户端 WebSocket 网关（认证：?client_id=&secret=）。"""
    state = ws.app.state
    client_id = ws.query_params.get("client_id")
    secret = ws.query_params.get("secret")
    db: Session = state.sessionmaker()
    try:
        client = registry.verify_client(db, client_id, secret)
    finally:
        db.close()
    if client is None:
        await ws.close(code=4401)
        return
    await state.client_gateway.handle(ws, client)
