"""客户端子系统测试：注册绑定 / 配置下发 / WS 网关 / 远程控制 / 脱敏 / 加密存储 / MySQL DDL 兼容。"""

from __future__ import annotations

import time

import pytest
from sqlalchemy import CreateTable
from sqlalchemy.dialects import mysql
from starlette.testclient import TestClient as SyncTestClient
from starlette.websockets import WebSocketDisconnect

from phonepilot.models import Base, Client, ClientSyncData
from phonepilot.privacy import (
    desensitize_obj,
    desensitize_text,
    mask_api_key,
    mask_email,
    mask_imei,
    mask_ipv4,
    mask_mac,
    mask_phone,
)


def wait_until(cond, timeout: float = 4.0, interval: float = 0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(interval)
    return False


# ---------------- 脱敏 ----------------
def test_desensitize_text_rules():
    assert mask_phone("13812345678") == "138****5678"
    assert mask_email("someone@example.com") == "s***@example.com"
    assert mask_imei("123456789012345") == "123456*******45"
    assert mask_ipv4("192.168.1.55") == "192.168.1.***"
    assert mask_mac("aa:bb:cc:dd:ee:ff") == "aa:bb:**:**:**:**"
    text = "联系 13812345678 或 foo@bar.com，设备 IMEI 123456789012345，网关 192.168.1.55"
    out = desensitize_text(text)
    assert "13812345678" not in out
    assert "foo@bar.com" not in out
    assert "123456789012345" not in out
    assert "192.168.1.55" not in out
    assert "138****5678" in out


def test_desensitize_obj_keys_and_nesting():
    payload = {
        "task": "打卡任务",
        "device": {"serial": "ABC123XYZ", "android_id": "deadbeefdeadbeef", "model": "Pixel 7"},
        "imei": "123456789012345",
        "note": "联系 13812345678",
        "steps": [{"action": "type", "text": "密码 13812345678"}],
        "ok": True,
        "count": 3,
    }
    out = desensitize_obj(payload)
    assert out["device"]["serial"].startswith("ABC") and "***" in out["device"]["serial"]
    assert "deadbeef" not in str(out["device"]["android_id"])
    assert "123456789012345" not in str(out["imei"])
    assert "13812345678" not in out["note"]
    assert "13812345678" not in out["steps"][0]["text"]
    assert out["ok"] is True
    assert out["count"] == 3


def test_mask_api_key():
    assert mask_api_key("") == ""
    assert mask_api_key("short") == "***"
    assert mask_api_key("sk-1234567890abcdef") == "sk-123***cdef"


# ---------------- 加密保险库 ----------------
def test_vault_roundtrip(tmp_path):
    from phonepilot.vault import Vault

    v = Vault(str(tmp_path))
    token = v.encrypt_json({"ai": {"api_key": "sk-secret"}, "data": {"retention_days": 30}})
    assert "sk-secret" not in token
    assert token.startswith("v1.")
    assert v.decrypt_json(token) == {"ai": {"api_key": "sk-secret"}, "data": {"retention_days": 30}}

    sealed = v.seal_text("ppc_plain_secret")
    assert "ppc_plain_secret" not in sealed
    assert v.open_text(sealed) == "ppc_plain_secret"


def test_vault_master_key_persists(tmp_path):
    from phonepilot.vault import Vault

    v1 = Vault(str(tmp_path))
    token = v1.seal_text("value1")
    v2 = Vault(str(tmp_path))  # 重新加载同一 key 文件
    assert v2.open_text(token) == "value1"


# ---------------- 注册与配置（REST） ----------------
async def test_client_register_and_config(client, sessionmaker):
    token = await _setup_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    r = await client.post(
        "/api/v1/clients/register",
        json={"uid": "client-uid-0001", "name": "我的 Mac 客户端", "platform": "macos",
              "hostname": "mac-mini", "app_version": "1.1.0", "mode": "local"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["secret"].startswith("ppc_")
    cid = data["id"]
    assert data["status"] == "offline"

    # 库里只存哈希
    with sessionmaker() as db:
        row = db.query(Client).filter(Client.id == cid).first()
        assert row.secret_hash != data["secret"]
        assert "ppc_" not in row.secret_hash

    # 下发配置（AI + 数据策略）
    r = await client.put(
        f"/api/v1/clients/{cid}/config",
        json={"ai": {"provider": "openai", "base_url": "https://api.openai.com/v1",
                     "api_key": "sk-abc123456789", "model": "gpt-4o-mini"},
              "data": {"sync_tasks": True, "sync_runs": True, "retention_days": 15}},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True

    # 读取：API Key 遮蔽
    r = await client.get(f"/api/v1/clients/{cid}/config", headers=headers)
    cfg = r.json()["config"]
    assert cfg["ai"]["api_key"] == "sk-abc***6789"
    assert cfg["data"]["retention_days"] == 15

    # 库中配置已加密
    with sessionmaker() as db:
        row = db.query(Client).filter(Client.id == cid).first()
        assert "sk-abc123456789" not in row.config_enc

    # 再次下发：api_key 留空 → 保留原值
    r = await client.put(
        f"/api/v1/clients/{cid}/config",
        json={"ai": {"provider": "openai", "base_url": "https://api.openai.com/v1",
                     "api_key": "", "model": "gpt-4o"},
              "data": {"sync_tasks": True, "sync_runs": False, "retention_days": 15}},
        headers=headers,
    )
    assert r.status_code == 200
    r = await client.get(f"/api/v1/clients/{cid}/config", headers=headers)
    assert r.json()["config"]["ai"]["model"] == "gpt-4o"
    assert r.json()["config"]["ai"]["api_key"] == "sk-abc***6789"


async def test_client_batch_config(client, sessionmaker):
    token = await _setup_admin(client)
    headers = {"Authorization": f"Bearer {token}"}
    ids = []
    for i in range(3):
        r = await client.post(
            "/api/v1/clients/register",
            json={"uid": f"batch-uid-{i:04d}", "name": f"批量客户端 {i}", "platform": "linux"},
            headers=headers,
        )
        assert r.status_code == 201
        ids.append(r.json()["id"])

    r = await client.post(
        "/api/v1/clients/config/batch",
        json={"client_ids": ids, "config": {
            "ai": {"provider": "openai", "api_key": "sk-batch-999888", "model": "gpt-4o-mini"},
            "data": {"sync_tasks": True, "sync_runs": True},
        }},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["count"] == 3 and all(item["ok"] for item in body["items"])

    with sessionmaker() as db:
        for cid in ids:
            row = db.query(Client).filter(Client.id == cid).first()
            assert row.config_enc and "sk-batch-999888" not in row.config_enc


# ---------------- WebSocket 网关全链路 ----------------
async def test_ws_gateway_full_flow(app, sessionmaker):
    tc = SyncTestClient(app)
    with tc:
        # 初始化管理员并登录
        r = tc.get("/api/v1/setup/status")
        if r.json()["needed"]:
            tc.post("/api/v1/setup", json={"username": "admin", "password": "admin12345"})
        r = tc.post("/api/v1/auth/login", json={"username": "admin", "password": "admin12345"})
        assert r.status_code == 200
        headers = {"Authorization": f"Bearer {r.json()['token']}"}

        # 注册客户端
        r = tc.post("/api/v1/clients/register", json={
            "uid": "ws-uid-0001", "name": "测试客户端", "platform": "windows",
            "hostname": "win-pc", "app_version": "1.1.0", "mode": "local",
        }, headers=headers)
        assert r.status_code == 201, r.text
        data = r.json()
        cid, secret = data["id"], data["secret"]

        # 错误密钥被拒绝
        with pytest.raises(WebSocketDisconnect):
            with tc.websocket_connect(f"/api/v1/client-link?client_id={cid}&secret=ppc_wrong"):
                pass

        # 正确连接
        with tc.websocket_connect(f"/api/v1/client-link?client_id={cid}&secret={secret}") as ws:
            welcome = ws.receive_json()
            assert welcome["t"] == "welcome"
            assert welcome["uid"] == "ws-uid-0001"

            # hello：上报模式与设备
            ws.send_json({"t": "hello", "mode": "sync", "config_revision": "", "devices": [
                {"serial": "REMOTE_SERIAL_1", "model": "Pixel 8", "android_version": "14",
                 "status": "online", "screen_size": "1080x2400"},
            ]})
            assert wait_until(lambda: tc.get("/api/v1/clients", headers=headers).json()["items"][0]["status"] == "online")
            items = tc.get("/api/v1/clients", headers=headers).json()["items"]
            assert items[0]["mode"] == "sync"
            assert items[0]["device_count"] == 1

            # 设备以「客户端中继」形式登记
            devices = tc.get("/api/v1/devices", headers=headers).json()["items"]
            remote = [d for d in devices if d["source"] == "client"]
            assert len(remote) == 1
            assert remote[0]["serial"] == f"REMOTE_SERIAL_1@c{cid}"
            remote_dev_id = remote[0]["id"]

            # 云端配置下发 → 客户端收到 config.push
            r = tc.put(f"/api/v1/clients/{cid}/config", json={
                "ai": {"provider": "openai", "api_key": "sk-ws-777", "model": "gpt-4o-mini"},
                "data": {"sync_tasks": True, "sync_runs": True},
            }, headers=headers)
            assert r.status_code == 200
            pushed = ws.receive_json()
            assert pushed["t"] == "config.push"
            assert pushed["config"]["ai"]["api_key"] == "sk-ws-777"

            # 服务端对客户端下发控制命令（REST → WS → 客户端执行 → 回传）
            import threading

            def responder():
                while True:
                    try:
                        msg = ws.receive_json()
                    except Exception:  # noqa: BLE001
                        return
                    if msg.get("t") == "cmd":
                        if msg["action"] == "screenshot":
                            ws.send_json({"t": "cmd.result", "id": msg["id"], "ok": True,
                                          "data": {"png_base64": "aVBob3Rv", "size": 6}})
                        else:
                            ws.send_json({"t": "cmd.result", "id": msg["id"], "ok": True, "data": {}})

            th = threading.Thread(target=responder, daemon=True)
            th.start()

            r = tc.post(f"/api/v1/clients/{cid}/commands",
                        json={"action": "screenshot", "args": {}}, headers=headers)
            assert r.status_code == 200, r.text
            assert r.json()["ok"] is True
            assert r.json()["data"]["png_base64"] == "aVBob3Rv"

            # 设备动作经 RoutingBackend 透明转发到客户端
            r = tc.post(f"/api/v1/devices/{remote_dev_id}/tap", json={"x": 500, "y": 900}, headers=headers)
            assert r.status_code == 200, r.text

            # 同步数据：客户端已脱敏 + 服务端纵深防御再脱敏 + 加密入库
            ws.send_json({"t": "sync", "kind": "run", "payload": {
                "task": "同步任务", "phone": "13812345678",
                "device": {"serial": "REMOTE_SERIAL_1", "imei": "123456789012345"},
                "status": "succeeded",
            }})
            assert wait_until(lambda: len(
                tc.get(f"/api/v1/clients/{cid}/sync-data?kind=run", headers=headers).json()["items"]
            ) == 1)
            items = tc.get(f"/api/v1/clients/{cid}/sync-data?kind=run", headers=headers).json()["items"]
            payload = items[0]["payload"]
            assert payload["phone"] == "138****5678"
            assert "123456789012345" not in str(payload["device"]["imei"])

            # 库中密文不含明文
            with sessionmaker() as db:
                rows = db.query(ClientSyncData).filter(ClientSyncData.client_id == cid).all()
                assert rows and "13812345678" not in rows[0].payload_enc

        # 断开后状态离线
        assert wait_until(lambda: tc.get("/api/v1/clients", headers=headers).json()["items"][0]["status"] == "offline")


async def test_gateway_command_offline(app):
    """客户端离线时命令返回明确错误码。"""
    tc = SyncTestClient(app)
    with tc:
        r = tc.get("/api/v1/setup/status")
        if r.json()["needed"]:
            tc.post("/api/v1/setup", json={"username": "admin", "password": "admin12345"})
        r = tc.post("/api/v1/auth/login", json={"username": "admin", "password": "admin12345"})
        headers = {"Authorization": f"Bearer {r.json()['token']}"}
        r = tc.post("/api/v1/clients/register", json={"uid": "offline-uid-0001", "name": "离线客户端"}, headers=headers)
        cid = r.json()["id"]
        r = tc.post(f"/api/v1/clients/{cid}/commands", json={"action": "screenshot", "args": {}}, headers=headers)
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "CLIENT_OFFLINE"


def test_gateway_file_token(app):
    """远程安装文件的签名 token 逻辑。"""
    import os
    import tempfile

    from phonepilot.clientlink.gateway import ClientGateway
    from phonepilot.vault import Vault

    with tempfile.TemporaryDirectory() as td:
        gateway = ClientGateway(app.state.sessionmaker, Vault(td), "test-secret-key-123")
        path = os.path.join(td, "demo.apk")
        with open(path, "wb") as f:
            f.write(b"PK-fake-apk")
        file_id, token = gateway.register_file(path)
        assert gateway.verify_file_token(file_id, token)
        assert not gateway.verify_file_token(file_id, "999999999.deadbeef")
        assert not gateway.verify_file_token(file_id, f"1.{token.split('.', 1)[1]}")  # 过期
        assert gateway.files[file_id] == path


# ---------------- MySQL DDL 兼容（离线编译检查） ----------------
def test_schema_compiles_against_mysql():
    """所有表 DDL 能在 MySQL 方言下编译（保留字/类型/长度检查）。"""
    dialect = mysql.dialect()
    compiled = []
    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=dialect))
        assert "CREATE TABLE" in ddl
        compiled.append(table.name)
    # 客户端子系统新表在列
    assert {"clients", "client_sync_data", "devices"}.issubset(set(compiled))


# ---------------- 工具 ----------------
async def _setup_admin(client) -> str:
    r = await client.get("/api/v1/setup/status")
    if r.json()["needed"]:
        r = await client.post("/api/v1/setup", json={"username": "admin", "password": "admin12345"})
        assert r.status_code == 201
    r = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin12345"})
    assert r.status_code == 200
    return r.json()["token"]
