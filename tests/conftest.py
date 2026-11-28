"""测试夹具：每个测试独立干净的数据库 + mock 设备后端 + HTTP 客户端。"""

from __future__ import annotations

import os
import sys

import httpx
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from phonepilot.config import Settings
from phonepilot.db import init_db, truncate_all
from phonepilot.device import mock_backend
from phonepilot.main import create_app


def _make_settings(tmpdir: str) -> Settings:
    # CI 的 MySQL 任务通过 PHONEPILOT_DATABASE_URL 指定真实 MySQL；
    # 本地开发缺省使用独立临时 SQLite，确保测试隔离。
    db_url = os.environ.get("PHONEPILOT_DATABASE_URL", f"sqlite:///{tmpdir}/test.db")
    return Settings(
        database_url=db_url,
        device_backend="mock",
        start_worker=False,
        start_scheduler=False,
        secret_key="test-secret-key-123",
        data_dir=f"{tmpdir}/data",
        artifacts_dir=f"{tmpdir}/artifacts",
        uploads_dir=f"{tmpdir}/uploads",
        llm_provider="mock",
        rate_limit_per_minute=10000,
    )


@pytest.fixture(scope="session")
def settings_obj(tmp_path_factory):
    base = str(tmp_path_factory.mktemp("pp"))
    os.makedirs(f"{base}/artifacts", exist_ok=True)
    os.makedirs(f"{base}/uploads", exist_ok=True)
    return _make_settings(base)


@pytest.fixture(scope="session")
def app(settings_obj):
    application = create_app(settings_obj)
    yield application


@pytest.fixture(scope="session")
def sessionmaker(app):
    return app.state.sessionmaker


@pytest.fixture(scope="session", autouse=True)
def _init_db(app):
    """session 开始时建表（不依赖 lifespan 的测试也能用库）。"""
    init_db(app.state.engine)


@pytest.fixture(autouse=True)
async def clean_db(app, sessionmaker):
    """每个测试前后清库并重置基础种子（设置/提示词）与 mock 设备状态。"""
    from phonepilot.db import seed_defaults

    mock_backend.reset_all()
    truncate_all(sessionmaker)
    seed_defaults(app.state.engine, with_examples=False)
    yield
    mock_backend.reset_all()
    truncate_all(sessionmaker)


@pytest.fixture
async def client(app):
    """带 lifespan 的异步客户端。"""
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
            yield c


@pytest.fixture
def state(app):
    return app.state.pp_state


async def setup_admin(client: httpx.AsyncClient, username: str = "admin", password: str = "admin12345") -> str:
    """初始化管理员并返回 token。"""
    r = await client.get("/api/v1/setup/status")
    assert r.status_code == 200
    if r.json()["needed"]:
        r = await client.post("/api/v1/setup", json={"username": username, "password": password, "seed_examples": True})
        assert r.status_code == 201, r.text
    r = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def refresh_devices(client: httpx.AsyncClient, token: str) -> list[dict]:
    r = await client.post("/api/v1/devices/refresh", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def run_one_step(client: httpx.AsyncClient, token: str, task_id: int, device_id: int) -> dict:
    """触发任务并驱动 worker tick 执行（绕过循环）。"""
    r = await client.post(f"/api/v1/tasks/{task_id}/run", json={"device_id": device_id}, headers=auth(token))
    assert r.status_code == 201, r.text
    run_id = r.json()["run_id"]
    return {"run_id": run_id}
