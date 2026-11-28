"""客户端注册表：绑定 / 密钥 / 配置下发 / 设备映射 / 同步数据入库。

安全设计：
- 客户端 secret 仅注册（或重置）时返回一次明文，库里只存 sha256；
- 云端下发配置（含 AI API Key）以 AES-GCM 加密后存储；
- 客户端同步数据入库前强制再脱敏一次（纵深防御），并以 AES-GCM 加密存储；
- 设备序列号属于控制面标识：devices 表保留原文用于命令路由，
  同步数据面（run/task/event）中的序列号依然会被脱敏。
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy.orm import Session

from phonepilot.core import audit_log, utcnow
from phonepilot.models import Client, ClientSyncData, Device
from phonepilot.privacy import desensitize_obj, mask_api_key
from phonepilot.schemas import ClientConfigSpec, ClientRegisterRequest
from phonepilot.vault import Vault


def new_client_secret() -> str:
    return "ppc_" + secrets.token_urlsafe(27)


def client_secret_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def namespaced_serial(client: Client, serial: str) -> str:
    """客户端中继设备的全局唯一序列号：{真实序列号}@c{client_id}。"""
    return f"{serial}@c{client.id}"


def real_serial(serial: str) -> str:
    return serial.rsplit("@c", 1)[0] if "@c" in serial else serial


# ---------------- 注册与认证 ----------------
def register_client(db: Session, user_id: int, username: str, req: ClientRegisterRequest) -> tuple[Client, str]:
    """按 uid 注册或重新绑定客户端；返回 (client, 一次性明文 secret)。"""
    client = db.query(Client).filter(Client.uid == req.uid).first()
    secret = new_client_secret()
    if client is None:
        client = Client(
            uid=req.uid,
            name=req.name or req.hostname or req.uid[:12],
            owner_user_id=user_id,
            platform=req.platform,
            hostname=req.hostname,
            app_version=req.app_version,
            mode=req.mode,
            secret_hash=client_secret_hash(secret),
            tags=[],
        )
        db.add(client)
        action = "clients.register"
    else:
        client.name = req.name or client.name
        client.owner_user_id = client.owner_user_id or user_id
        client.platform = req.platform
        client.hostname = req.hostname
        client.app_version = req.app_version
        client.mode = req.mode
        client.secret_hash = client_secret_hash(secret)
        action = "clients.rebind"
    db.commit()
    audit_log(db, user_id, username, action, "client", client.id, {"uid": req.uid, "platform": req.platform})
    return client, secret


def verify_client(db: Session, client_id: int | None, secret: str | None) -> Client | None:
    """WebSocket 网关认证：client_id + secret。"""
    if not client_id or not secret:
        return None
    try:
        cid = int(client_id)
    except (TypeError, ValueError):
        return None
    client = db.query(Client).filter(Client.id == cid).first()
    if client is None or client.secret_hash != client_secret_hash(secret):
        return None
    return client


# ---------------- 配置（云端下发） ----------------
KEEP_MARKERS = ("", "__keep__")


def set_client_config(
    db: Session, vault: Vault, client: Client, spec: ClientConfigSpec, actor_id: int, actor_name: str
) -> dict:
    """写入（加密）并更新配置；api_key 传空或 __keep__ 表示保留原值。"""
    current = {"ai": {}}
    if client.config_enc:
        try:
            current = vault.decrypt_json(client.config_enc)
        except ValueError:
            current = {"ai": {}}
    ai = spec.ai.model_dump()
    if ai.get("api_key") in KEEP_MARKERS:
        ai["api_key"] = current.get("ai", {}).get("api_key", "")
    config = {"ai": ai, "data": spec.data.model_dump(), "revision": utcnow().isoformat(), "updated_by": actor_name}
    client.config_enc = vault.encrypt_json(config)
    client.config_revision = config["revision"]
    client.config_updated_at = utcnow()
    db.commit()
    audit_log(
        db, actor_id, actor_name, "clients.config_push", "client", client.id,
        {"revision": config["revision"], "model": ai.get("model", "")},
    )
    return config


def get_client_config(vault: Vault, client: Client, reveal_secrets: bool = False) -> dict:
    """读取（解密）配置；默认对 API Key 做遮蔽展示。"""
    if not client.config_enc:
        return {}
    try:
        config = vault.decrypt_json(client.config_enc)
    except ValueError:
        return {"error": "解密失败（主密钥是否变更？）"}
    if not reveal_secrets:
        ai = dict(config.get("ai", {}))
        ai["api_key"] = mask_api_key(ai.get("api_key", ""))
        config = {**config, "ai": ai}
    return config


# ---------------- 设备映射（控制面） ----------------
def upsert_client_devices(db: Session, client: Client, devices: list[dict]) -> int:
    """按客户端上报的设备列表 upsert devices 表（source=client）。"""
    known = {d.serial: d for d in db.query(Device).filter(Device.client_uid == client.uid).all()}
    seen = set()
    online = 0
    for item in devices[:100]:
        raw_serial = str(item.get("serial", "")).strip()
        if not raw_serial:
            continue
        serial = namespaced_serial(client, raw_serial)[:127]
        dev = known.get(serial)
        if dev is None:
            dev = db.query(Device).filter(Device.serial == serial).first()
            if dev is None:
                dev = Device(serial=serial, name=str(item.get("model") or raw_serial), tags=[])
                db.add(dev)
        dev.source = "client"
        dev.client_uid = client.uid
        dev.model = str(item.get("model") or dev.model or "")
        dev.android_version = str(item.get("android_version") or dev.android_version or "")
        dev.screen_size = str(item.get("screen_size") or dev.screen_size or "")
        dev.connection_type = "client-relay"
        status = str(item.get("status") or "offline")
        dev.status = "online" if status == "online" else "offline"
        if dev.status == "online":
            online += 1
            dev.last_seen_at = utcnow()
        seen.add(serial)
    for serial, dev in known.items():
        if serial not in seen:
            dev.status = "offline"
    db.commit()
    return online


# ---------------- 同步数据（数据面） ----------------
def ingest_sync(db: Session, vault: Vault, client: Client, kind: str, payload: dict) -> dict:
    """同步数据入库：再次脱敏（纵深防御）→ AES-GCM 加密存储 → 指纹去重 → 按保留期清理。"""
    kind = str(kind or "event")[:32]
    payload = desensitize_obj(payload if isinstance(payload, (dict, list)) else {"value": str(payload)})
    fingerprint = hashlib.sha256(
        repr(sorted(payload.items(), key=lambda kv: str(kv[0]))).encode("utf-8") if isinstance(payload, dict)
        else repr(payload).encode("utf-8")
    ).hexdigest()[:40]
    last = (
        db.query(ClientSyncData)
        .filter(ClientSyncData.client_id == client.id, ClientSyncData.kind == kind)
        .order_by(ClientSyncData.id.desc())
        .first()
    )
    if last is not None and last.fingerprint == fingerprint:
        return {"stored": False, "reason": "unchanged", "id": last.id}
    row = ClientSyncData(
        client_id=client.id,
        kind=kind,
        payload_enc=vault.encrypt_json(payload),
        payload_size=len(repr(payload)),
        fingerprint=fingerprint,
    )
    db.add(row)
    # 保留期清理（客户端未上报配置时默认 30 天）
    retention_days = 30
    if client.config_enc:
        try:
            retention_days = int(vault.decrypt_json(client.config_enc).get("data", {}).get("retention_days", 30))
        except (ValueError, TypeError, KeyError):
            retention_days = 30
    cutoff = utcnow() - timedelta(days=max(1, retention_days))
    db.query(ClientSyncData).filter(
        ClientSyncData.client_id == client.id, ClientSyncData.created_at < cutoff
    ).delete(synchronize_session=False)
    if kind == "device" and isinstance(payload, dict):
        upsert_client_devices(db, client, payload.get("devices", []))
    db.commit()
    return {"stored": True, "id": row.id}


def load_sync_data(db: Session, vault: Vault, client: Client, kind: str | None = None, limit: int = 50) -> list[dict]:
    """读取同步数据（解密），供管理员在 Web UI 查看。"""
    q = db.query(ClientSyncData).filter(ClientSyncData.client_id == client.id)
    if kind:
        q = q.filter(ClientSyncData.kind == kind)
    rows = q.order_by(ClientSyncData.id.desc()).limit(min(limit, 200)).all()
    out = []
    for r in rows:
        try:
            payload = vault.decrypt_json(r.payload_enc)
        except ValueError:
            payload = {"error": "解密失败"}
        out.append({
            "id": r.id, "kind": r.kind, "payload": payload, "size": r.payload_size,
            "fingerprint": r.fingerprint,
            "created_at": r.created_at.isoformat() + "Z" if r.created_at else None,
        })
    return out


def client_dict(client: Client, online: bool = False, device_count: int = 0) -> dict:
    return {
        "id": client.id,
        "uid": client.uid,
        "name": client.name,
        "platform": client.platform,
        "hostname": client.hostname,
        "app_version": client.app_version,
        "mode": client.mode,
        "status": "online" if online else client.status,
        "allow_remote_control": client.allow_remote_control,
        "allow_config_push": client.allow_config_push,
        "config_revision": client.config_revision,
        "config_updated_at": client.config_updated_at.isoformat() + "Z" if client.config_updated_at else None,
        "has_config": bool(client.config_enc),
        "last_seen_at": client.last_seen_at.isoformat() + "Z" if client.last_seen_at else None,
        "device_count": device_count,
        "tags": client.tags or [],
        "created_at": client.created_at.isoformat() + "Z" if client.created_at else None,
    }
