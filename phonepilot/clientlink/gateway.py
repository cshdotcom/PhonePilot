"""客户端网关：WebSocket 在线连接、命令转发、配置推送、心跳与同步入库。

消息协议（JSON，t = 消息类型）：

服务端 → 客户端：
  {"t":"welcome", "client_id", "uid", "server_version"}
  {"t":"config.push", "revision", "config": {...}}          # 云端下发配置
  {"t":"cmd", "id", "action", "args": {...}}                # 控制命令（设备操控等）
  {"t":"ping", "ts"}

客户端 → 服务端：
  {"t":"hello", "mode", "devices":[...], "config_revision"} # 连接后第一条
  {"t":"status", "mode", "devices":[...]}                   # 状态/设备变化上报
  {"t":"cmd.result", "id", "ok", "data", "error"}           # 命令结果
  {"t":"sync", "kind", "payload"}                           # 同步数据（客户端已脱敏）
  {"t":"pong"}

认证：?client_id=<id>&secret=<ppc_...>（secret 库中仅存 sha256）。
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import secrets
import time
from urllib.parse import quote

from fastapi import WebSocket, WebSocketDisconnect

from phonepilot import __version__
from phonepilot.core import AppError, utcnow
from phonepilot.models import Client
from phonepilot.vault import Vault

from . import registry

logger = logging.getLogger("phonepilot.clients")

CMD_TIMEOUT_DEFAULT = 30.0
FILE_TOKEN_TTL = 600  # 安装包下载链接有效期（秒）


class ClientGateway:
    """进程内客户端连接与命令路由表。"""

    def __init__(self, sessionmaker, vault: Vault, secret_key: str):
        self.sessionmaker = sessionmaker
        self.vault = vault
        self.secret_key = secret_key
        self.conns: dict[str, WebSocket] = {}  # client_uid -> ws
        self.base_urls: dict[str, str] = {}  # client_uid -> 服务端对客户端可达的基址
        self.device_owners: dict[str, str] = {}  # 名空间序列号 -> client_uid
        self.pending: dict[str, tuple[asyncio.Future, str]] = {}  # cmd_id -> (future, client_uid)
        self.files: dict[str, str] = {}  # file_id -> 服务器本地路径（远程安装）
        self._seq = 0

    # ---------------- 在线状态 ----------------
    def online_uids(self) -> set[str]:
        return set(self.conns.keys())

    def is_online(self, uid: str) -> bool:
        return uid in self.conns

    def device_owner(self, serial: str) -> str | None:
        """控制面路由：设备序列号 → 在线客户端 uid。"""
        uid = self.device_owners.get(serial)
        return uid if uid in self.conns else None

    # ---------------- 发送 ----------------
    async def send_to(self, uid: str, message: dict) -> bool:
        ws = self.conns.get(uid)
        if ws is None:
            return False
        try:
            await ws.send_json(message)
            return True
        except Exception:  # noqa: BLE001
            return False

    async def push_config(self, client: Client) -> bool:
        """把最新云端配置推送给在线客户端。"""
        if not client.config_enc:
            return False
        try:
            config = self.vault.decrypt_json(client.config_enc)
        except ValueError:
            return False
        return await self.send_to(
            client.uid, {"t": "config.push", "revision": client.config_revision, "config": config}
        )

    async def _push_pending_config(self, client_id: int, reported_revision: str | None = None) -> None:
        """客户端 hello 上报的配置版本落后时自动补推。"""
        with self.sessionmaker() as db:
            row = db.query(Client).filter(Client.id == client_id).first()
            if row is None or not row.config_enc:
                return
            if reported_revision is None or str(reported_revision) != row.config_revision:
                await self.push_config(row)

    async def kick(self, uid: str, reason: str = "") -> bool:
        ws = self.conns.get(uid)
        if ws is None:
            return False
        try:
            await ws.send_json({"t": "kick", "reason": reason})
            await ws.close(code=1000)
        except Exception:  # noqa: BLE001
            pass
        return True

    # ---------------- 命令转发 ----------------
    async def forward(self, uid: str, action: str, args: dict, timeout: float = CMD_TIMEOUT_DEFAULT) -> dict:
        """向在线客户端转发一条控制命令并等待结果。"""
        ws = self.conns.get(uid)
        if ws is None:
            raise AppError("CLIENT_OFFLINE", "客户端当前不在线", 409)
        self._seq += 1
        cid = f"cmd{self._seq}.{secrets.token_hex(4)}"
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self.pending[cid] = (fut, uid)
        try:
            await ws.send_json({"t": "cmd", "id": cid, "action": action, "args": args})
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError as e:
            raise AppError("CLIENT_TIMEOUT", f"客户端命令超时（{timeout:.0f}s）", 504) from e
        finally:
            self.pending.pop(cid, None)

    # ---------------- 远程安装文件签发 ----------------
    def register_file(self, path: str) -> tuple[str, str]:
        """登记服务器本地文件，返回 (file_id, 签名 token) 供客户端下载。"""
        file_id = secrets.token_hex(12)
        self.files[file_id] = path
        exp = int(time.time()) + FILE_TOKEN_TTL
        token = hmac.new(self.secret_key.encode(), f"{file_id}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
        return file_id, f"{exp}.{token}"

    def verify_file_token(self, file_id: str, token: str) -> bool:
        try:
            exp_str, sig = token.split(".", 1)
            if int(exp_str) < time.time():
                return False
            expect = hmac.new(self.secret_key.encode(), f"{file_id}:{exp_str}".encode(), hashlib.sha256).hexdigest()[:32]
            return hmac.compare_digest(sig, expect)
        except Exception:  # noqa: BLE001
            return False

    def file_url(self, uid: str, path: str) -> str | None:
        """生成对客户端可达的下载 URL（基址取自该客户端握手来源）。"""
        base = self.base_urls.get(uid, "").rstrip("/")
        if not base:
            return None
        file_id, token = self.register_file(path)
        return f"{base}/api/v1/clients/files/{file_id}?token={quote(token)}"

    # ---------------- WebSocket 生命周期 ----------------
    async def handle(self, ws: WebSocket, client: Client) -> None:
        await ws.accept()
        self.conns[client.uid] = ws
        base = ""
        host = ws.headers.get("host", "")
        if host:
            base = f"{'https' if ws.url.scheme == 'wss' else 'http'}://{host}"
            self.base_urls[client.uid] = base
        self._mark_status(client.id, "online")
        logger.info("客户端上线: uid=%s platform=%s base=%s", client.uid, client.platform, base)
        try:
            await ws.send_json(
                {"t": "welcome", "client_id": client.id, "uid": client.uid, "server_version": __version__}
            )
            hello_seen = False
            while True:
                msg = await ws.receive_json()
                t = msg.get("t")
                if t == "hello" or t == "status":
                    hello_seen = True
                    self._handle_status(client, msg)
                    if t == "hello":
                        await self._push_pending_config(client.id, msg.get("config_revision"))
                elif t == "cmd.result":
                    self._resolve_command(msg)
                elif t == "sync":
                    self._handle_sync(client.id, msg)
                elif t == "pong":
                    pass
                else:
                    logger.debug("未知客户端消息类型: %s", t)
            _ = hello_seen
        except (WebSocketDisconnect, RuntimeError):
            pass
        except Exception as e:  # noqa: BLE001
            logger.warning("客户端连接异常(%s): %s", client.uid, e)
        finally:
            self._cleanup(client)

    # ---------------- 内部处理 ----------------
    def _handle_status(self, client: Client, msg: dict) -> None:
        mode = str(msg.get("mode") or client.mode)
        if mode not in ("cloud", "local", "sync"):
            mode = "local"
        devices = msg.get("devices") or []
        with self.sessionmaker() as db:
            row = db.query(Client).filter(Client.id == client.id).first()
            if row is not None:
                row.mode = mode
                row.last_seen_at = utcnow()
                row.status = "online"
                if msg.get("app_version"):
                    row.app_version = str(msg["app_version"])[:32]
                db.commit()
                # 同步控制面设备映射
                old = {s for s, u in self.device_owners.items() if u == client.uid}
                new = set()
                for item in devices[:100]:
                    serial = str(item.get("serial", "")).strip()
                    if serial:
                        new.add(registry.namespaced_serial(row, serial)[:127])
                for serial in new:
                    self.device_owners[serial] = client.uid
                for serial in old - new:
                    self.device_owners.pop(serial, None)
                registry.upsert_client_devices(db, row, devices)

    def _resolve_command(self, msg: dict) -> None:
        cid = str(msg.get("id", ""))
        entry = self.pending.get(cid)
        if entry is None:
            return
        fut, _uid = entry
        if not fut.done():
            fut.set_result({
                "ok": bool(msg.get("ok")),
                "data": msg.get("data") or {},
                "error": msg.get("error") or {},
            })

    def _handle_sync(self, client_id: int, msg: dict) -> None:
        kind = str(msg.get("kind") or "event")
        payload = msg.get("payload")
        if payload is None:
            return
        with self.sessionmaker() as db:
            client = db.query(Client).filter(Client.id == client_id).first()
            if client is None:
                return
            try:
                registry.ingest_sync(db, self.vault, client, kind, payload)
            except Exception as e:  # noqa: BLE001
                logger.exception("同步数据入库失败(client=%s): %s", client_id, e)

    def _mark_status(self, client_id: int, status: str) -> None:
        with self.sessionmaker() as db:
            row = db.query(Client).filter(Client.id == client_id).first()
            if row is not None:
                row.status = status
                row.last_seen_at = utcnow()
                db.commit()

    def _cleanup(self, client: Client) -> None:
        self.conns.pop(client.uid, None)
        self.base_urls.pop(client.uid, None)
        for serial in [s for s, u in self.device_owners.items() if u == client.uid]:
            self.device_owners.pop(serial, None)
        for _cid, (fut, uid) in list(self.pending.items()):
            if uid == client.uid and not fut.done():
                fut.set_result({"ok": False, "data": {}, "error": {"code": "CLIENT_OFFLINE", "message": "客户端连接已断开"}})
        self._mark_status(client.id, "offline")
        logger.info("客户端离线: uid=%s", client.uid)
