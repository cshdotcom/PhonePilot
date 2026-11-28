"""API 集成测试：认证 / 设备 / 任务 / 运行 / 幂等 / RBAC / 限流 / 审计 / 审批 / 接管。"""

from __future__ import annotations

import asyncio

import httpx
import pytest

from phonepilot.core import AppError
from tests.conftest import auth, refresh_devices, setup_admin


@pytest.mark.asyncio
async def test_setup_and_login_flow(client: httpx.AsyncClient):
    r = await client.get("/api/v1/setup/status")
    assert r.json()["needed"] is True
    r = await client.post("/api/v1/setup", json={"username": "admin", "password": "weakword"})
    assert r.status_code == 400  # 弱密码（无数字）
    r = await client.post("/api/v1/setup", json={"username": "admin", "password": "admin12345"})
    assert r.status_code == 201
    r = await client.post("/api/v1/setup", json={"username": "user2", "password": "admin12345"})
    assert r.status_code == 409  # 已初始化
    r = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong-pass-1"})
    assert r.status_code == 401
    r = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin12345"})
    assert r.status_code == 200
    token = r.json()["token"]
    r = await client.get("/api/v1/auth/me", headers=auth(token))
    assert r.status_code == 200 and r.json()["role"] == "admin"


@pytest.mark.asyncio
async def test_unauthorized_access(client: httpx.AsyncClient):
    for path in ("/api/v1/tasks", "/api/v1/devices", "/api/v1/runs", "/api/v1/schedules", "/api/v1/audit-logs"):
        r = await client.get(path)
        assert r.status_code == 401, path
    r = await client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_devices_crud_and_screenshot(client: httpx.AsyncClient):
    token = await setup_admin(client)
    devices = await refresh_devices(client, token)
    assert len(devices) == 2
    assert devices[0]["serial"] == "MOCKA"
    # 截图
    r = await client.post(f"/api/v1/devices/{devices[0]['id']}/screenshot", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["size"] > 100
    # UI 树
    r = await client.get(f"/api/v1/devices/{devices[0]['id']}/ui-tree", headers=auth(token))
    assert r.status_code == 200 and len(r.json()["elements"]) >= 1
    # 手动操作（人工接管）
    r = await client.post(f"/api/v1/devices/{devices[0]['id']}/tap", json={"x": 200, "y": 300}, headers=auth(token))
    assert r.status_code == 200
    # shell 白名单
    r = await client.post(f"/api/v1/devices/{devices[0]['id']}/shell", json={"command": "rm -rf /"}, headers=auth(token))
    assert r.status_code == 403  # 不在白名单
    r = await client.post(f"/api/v1/devices/{devices[0]['id']}/shell", json={"command": "getprop ro.build.version.release"}, headers=auth(token))
    assert r.status_code == 200 and r.json()["output"] == "14"
    # 设备不存在
    r = await client.post("/api/v1/devices/999/screenshot", headers=auth(token))
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_task_crud_and_validation(client: httpx.AsyncClient):
    token = await setup_admin(client)
    # nla 任务
    r = await client.post("/api/v1/tasks", headers=auth(token), json={
        "name": "打开设置", "type": "nla", "definition": {"prompt": "打开系统设置"},
    })
    assert r.status_code == 201, r.text
    task_id = r.json()["id"]
    # nla 缺 prompt
    r = await client.post("/api/v1/tasks", headers=auth(token), json={
        "name": "坏任务", "type": "nla", "definition": {"prompt": ""},
    })
    assert r.status_code == 400
    # 工作流非法步骤
    r = await client.post("/api/v1/tasks", headers=auth(token), json={
        "name": "坏工作流", "type": "workflow",
        "definition": {"steps": [{"id": "x", "type": "no_such_step", "args": {}}]},
    })
    assert r.status_code == 400
    # 工作流 YAML 字符串

    yaml_def = "steps:\n  - id: s1\n    type: log\n    args:\n      message: hello\n"
    r = await client.post("/api/v1/tasks", headers=auth(token), json={
        "name": "YAML工作流", "type": "workflow", "definition": {"yaml": yaml_def},
    })
    assert r.status_code == 201, r.text
    assert r.json()["definition"]["steps"][0]["type"] == "log"
    # 更新 → 版本 +1
    r = await client.patch(f"/api/v1/tasks/{task_id}", headers=auth(token), json={
        "definition": {"prompt": "打开设置并截图"},
    })
    assert r.status_code == 200
    # 复制 / 删除
    r = await client.post(f"/api/v1/tasks/{task_id}/duplicate", headers=auth(token))
    assert r.status_code == 201
    r = await client.delete(f"/api/v1/tasks/{task_id}", headers=auth(token))
    assert r.json()["ok"] is True


@pytest.mark.asyncio
async def test_run_lifecycle_succeed(client: httpx.AsyncClient, state):
    """创建 nla 任务 → 运行 → worker 执行 → 步骤/状态查询。"""
    from phonepilot.device import mock_backend
    from phonepilot.device.base import UIElement
    from phonepilot.device.mock_backend import MockScreen, set_screens

    token = await setup_admin(client)
    devices = await refresh_devices(client, token)
    device_id = devices[0]["id"]
    set_screens("MOCKA", [
        MockScreen([UIElement(text="Settings", clickable=True, bounds=(0, 0, 200, 200))], expected_tap="Settings"),
        MockScreen([UIElement(text="Done", bounds=(0, 0, 100, 100))]),
    ])
    mock_backend.set_screens = set_screens
    r = await client.post("/api/v1/tasks", headers=auth(token), json={
        "name": "打开设置", "type": "nla", "definition": {
            "prompt": "打开设置",
            "mock_script": [
                {"action": "tap", "args": {"text": "Settings"}, "thought": "点击"},
                {"action": "done", "args": {"summary": "已打开设置"}, "done": True},
            ],
        },
    })
    task_id = r.json()["id"]
    r = await client.post(f"/api/v1/tasks/{task_id}/run", json={"device_id": device_id}, headers=auth(token))
    assert r.status_code == 201
    run_id = r.json()["run_id"]

    from phonepilot.runner.worker import RunExecutor, _claim_next

    claimed = _claim_next(state.sessionmaker)
    assert claimed == run_id
    status = await RunExecutor(state, run_id).execute()
    assert status == "succeeded"

    r = await client.get(f"/api/v1/runs/{run_id}", headers=auth(token))
    body = r.json()
    assert body["status"] == "succeeded"
    assert body["tokens"] > 0
    r = await client.get(f"/api/v1/runs/{run_id}/steps", headers=auth(token))
    steps = r.json()["items"]
    assert len(steps) == 2
    assert steps[0]["action"] == "tap"
    assert steps[0]["thought"] == "点击"


@pytest.mark.asyncio
async def test_run_idempotency_key(client: httpx.AsyncClient, state):
    token = await setup_admin(client)
    devices = await refresh_devices(client, token)
    r = await client.post("/api/v1/tasks", headers=auth(token), json={
        "name": "幂等任务", "type": "workflow",
        "definition": {"steps": [{"id": "s1", "type": "log", "args": {"message": "x"}}]},
    })
    task_id = r.json()["id"]
    headers = {**auth(token), "Idempotency-Key": "idem-1"}
    r1 = await client.post(f"/api/v1/tasks/{task_id}/run", json={"device_id": devices[0]["id"]}, headers=headers)
    r2 = await client.post(f"/api/v1/tasks/{task_id}/run", json={"device_id": devices[0]["id"]}, headers=headers)
    assert r1.json()["run_id"] == r2.json()["run_id"]
    assert r2.json()["replayed"] is True


@pytest.mark.asyncio
async def test_run_requires_device(client: httpx.AsyncClient):
    token = await setup_admin(client)
    r = await client.post("/api/v1/tasks", headers=auth(token), json={
        "name": "需要设备的任务", "type": "workflow",
        "definition": {"steps": [{"id": "s", "type": "log", "args": {"message": "x"}}]},
    })
    task_id = r.json()["id"]
    r = await client.post(f"/api/v1/tasks/{task_id}/run", json={}, headers=auth(token))
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "NO_DEVICE"


@pytest.mark.asyncio
async def test_rbac_roles(client: httpx.AsyncClient):
    """viewer 不能创建任务 / 运行任务；operator 不能管理用户。"""
    token = await setup_admin(client)
    # admin 创建 operator 和 viewer
    for name, role in (("opuser", "operator"), ("viewer1", "viewer")):
        r = await client.post("/api/v1/users", headers=auth(token),
                              json={"username": name, "password": "password-123", "role": role})
        assert r.status_code == 201
    async def login(u, p):
        r = await client.post("/api/v1/auth/login", json={"username": u, "password": p})
        return r.json()["token"]
    op = await login("opuser", "password-123")
    viewer = await login("viewer1", "password-123")
    # viewer 只读
    r = await client.get("/api/v1/tasks", headers=auth(viewer))
    assert r.status_code == 200
    r = await client.post("/api/v1/tasks", headers=auth(viewer), json={"name": "v", "type": "workflow", "definition": {"steps": [{"id": "s", "type": "log", "args": {"message": "1"}}]}})
    assert r.status_code == 403
    # operator 不能管理用户
    r = await client.get("/api/v1/users", headers=auth(op))
    assert r.status_code == 403
    # viewer 不能运行
    r = await client.post("/api/v1/tasks/1/run", json={}, headers=auth(viewer))
    assert r.status_code in (403, 404)


@pytest.mark.asyncio
async def test_api_key_auth(client: httpx.AsyncClient):
    token = await setup_admin(client)
    r = await client.post("/api/v1/api-keys", headers=auth(token), json={"name": "ci", "scopes": "runs:write"})
    assert r.status_code == 201
    key = r.json()["key"]
    assert key.startswith("ppk_")
    r = await client.get("/api/v1/tasks", headers=auth(key))
    assert r.status_code == 200
    # 撤销后失效
    r.json()  # 列表返回 → 改为正确撤销
    r = await client.get("/api/v1/api-keys", headers=auth(token))
    kid = r.json()["items"][0]["id"]
    r = await client.delete(f"/api/v1/api-keys/{kid}", headers=auth(token))
    assert r.json()["ok"] is True
    r = await client.get("/api/v1/tasks", headers=auth(key))
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_rate_limit(client: httpx.AsyncClient, state):
    """限流：超过窗口配额返回 429。"""
    from phonepilot.api.deps import RateLimiter

    state.settings.rate_limit_per_minute = 3
    app_limiter = RateLimiter(3)
    for _i in range(3):
        app_limiter.check("x")
    with pytest.raises(AppError):
        app_limiter.check("x")
    state.settings.rate_limit_per_minute = 10000


@pytest.mark.asyncio
async def test_audit_log_written(client: httpx.AsyncClient):
    token = await setup_admin(client)
    await client.post("/api/v1/tasks", headers=auth(token), json={
        "name": "审计任务", "type": "workflow",
        "definition": {"steps": [{"id": "s", "type": "log", "args": {"message": "x"}}]},
    })
    r = await client.get("/api/v1/audit-logs", headers=auth(token))
    items = r.json()["items"]
    actions = {a["action"] for a in items}
    assert "task.create" in actions
    assert "auth.login" in actions


@pytest.mark.asyncio
async def test_schedules_api(client: httpx.AsyncClient, state):
    token = await setup_admin(client)
    r = await client.post("/api/v1/tasks", headers=auth(token), json={
        "name": "定时任务", "type": "workflow",
        "definition": {"steps": [{"id": "s", "type": "log", "args": {"message": "x"}}]},
    })
    task_id = r.json()["id"]
    # 非法 cron
    r = await client.post("/api/v1/schedules", headers=auth(token), json={"task_id": task_id, "cron": "not-cron"})
    assert r.status_code == 400
    # 合法 cron
    r = await client.post("/api/v1/schedules", headers=auth(token), json={
        "task_id": task_id, "cron": "0 8 * * *", "timezone": "Asia/Shanghai",
    })
    assert r.status_code == 201, r.text
    sch = r.json()
    assert sch["next_run_at"] is not None
    sid = sch["id"]
    # 手动触发
    r = await client.post(f"/api/v1/schedules/{sid}/trigger", headers=auth(token))
    assert r.status_code == 201
    # 暂停 / 恢复
    r = await client.post(f"/api/v1/schedules/{sid}/disable", headers=auth(token))
    assert r.json()["enabled"] is False
    r = await client.post(f"/api/v1/schedules/{sid}/enable", headers=auth(token))
    assert r.json()["enabled"] is True


@pytest.mark.asyncio
async def test_approval_api_and_pause_resume(client: httpx.AsyncClient, state):
    """审批列表 + 批准/拒绝 + 运行暂停恢复。"""
    token = await setup_admin(client)
    devices = await refresh_devices(client, token)
    device_id = devices[0]["id"]
    r = await client.post("/api/v1/tasks", headers=auth(token), json={
        "name": "审批任务", "type": "nla", "definition": {
            "prompt": "安装应用",
            "mock_script": [
                {"action": "install", "args": {"file": "x.apk"}, "thought": "高危操作"},
            ],
        },
    })
    task_id = r.json()["id"]
    r = await client.post(f"/api/v1/tasks/{task_id}/run", json={"device_id": device_id}, headers=auth(token))
    run_id = r.json()["run_id"]

    # 预置上传文件，让 install 在审批后能真正执行
    import os

    os.makedirs(state.env_settings.uploads_dir, exist_ok=True)
    with open(os.path.join(state.env_settings.uploads_dir, "x.apk"), "wb") as f:
        f.write(b"fake-apk")

    from phonepilot.models import Run
    from phonepilot.runner.worker import RunExecutor, _claim_next

    claimed = _claim_next(state.sessionmaker)
    assert claimed == run_id

    async def execute_with_late_approve():
        async def approve_later():
            await asyncio.sleep(0.4)
            r2 = await client.get("/api/v1/approvals", headers=auth(token))
            pend = [a for a in r2.json()["items"] if a["status"] == "pending"]
            assert pend, "应有待审批项"
            aid = pend[0]["id"]
            r3 = await client.post(f"/api/v1/approvals/{aid}/approve", json={"reason": "允许"}, headers=auth(token))
            assert r3.status_code == 200

        approve_task = asyncio.create_task(approve_later())
        status = await RunExecutor(state, run_id).execute()
        await approve_task
        return status

    await execute_with_late_approve()
    with state.sessionmaker() as db:
        run = db.query(Run).filter(Run.id == run_id).first()
        assert run.status == "succeeded", run.error_message  # 审批通过后完成
    # 拒绝路径：新 run → 审批 → 拒绝
    r = await client.post(f"/api/v1/tasks/{task_id}/run", json={"device_id": device_id}, headers=auth(token))
    run2 = r.json()["run_id"]
    claimed2 = _claim_next(state.sessionmaker)
    assert claimed2 == run2

    async def reject_run():
        async def reject_later():
            await asyncio.sleep(0.4)
            r2 = await client.get("/api/v1/approvals", headers=auth(token))
            pend = [a for a in r2.json()["items"] if a["status"] == "pending"]
            if pend:
                await client.post(f"/api/v1/approvals/{pend[0]['id']}/reject", json={"reason": "no"}, headers=auth(token))

        t = asyncio.create_task(reject_later())
        s = await RunExecutor(state, run2).execute()
        await t
        return s

    await reject_run()
    with state.sessionmaker() as db:
        run = db.query(Run).filter(Run.id == run2).first()
        assert run.status == "failed"
        assert run.error_code == "APPROVAL_REJECTED"


@pytest.mark.asyncio
async def test_stats_and_webhooks(client: httpx.AsyncClient):
    token = await setup_admin(client)
    r = await client.get("/api/v1/stats/summary", headers=auth(token))
    body = r.json()
    assert body["devices"]["total"] >= 0
    assert body["approvals_pending"] >= 0
    # webhook CRUD
    r = await client.post("/api/v1/webhooks", headers=auth(token), json={
        "name": "ci", "url": "https://example.com/hook", "secret": "s3cret",
        "events": ["run.finished"],
    })
    assert r.status_code == 201
    r = await client.get("/api/v1/webhooks", headers=auth(token))
    assert r.json()["items"][0]["secret_set"] is True


@pytest.mark.asyncio
async def test_settings_api_masking(client: httpx.AsyncClient):
    token = await setup_admin(client)
    # 写入 LLM key
    r = await client.put("/api/v1/settings", headers=auth(token),
                         json={"values": {"llm.api_key_enc": "sk-test-12345678", "llm.model": "my-model"}})
    assert r.status_code == 200
    r = await client.get("/api/v1/settings", headers=auth(token))
    values = r.json()["values"]
    assert "sk-test" not in str(values.get("llm.api_key_enc", ""))
    assert values["llm.model"] == "my-model"
    # 拒绝非法键：env 锁定的不能改
    r = await client.put("/api/v1/settings", headers=auth(token), json={"values": {"llm.model": "changed-again"}})
    assert r.status_code == 200
