"""FastAPI 应用工厂：standalone 单进程 = API + Worker + 调度器。"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.staticfiles import StaticFiles

from phonepilot import APP_NAME, __version__
from phonepilot.agent.engine import EngineState
from phonepilot.api import api_router
from phonepilot.clientlink.gateway import ClientGateway
from phonepilot.clientlink.routing import RoutingBackend
from phonepilot.config import Settings
from phonepilot.core import AppError, EventHub, mask_secrets
from phonepilot.db import build_engine, init_db, seed_defaults
from phonepilot.device.manager import DeviceManager, build_backend
from phonepilot.vault import Vault

logging.basicConfig(
    level=os.environ.get("PHONEPILOT_LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("phonepilot")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = build_engine(settings.database_url)
    sessionmaker = __import__("sqlalchemy.orm", fromlist=["sessionmaker"]).sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(engine)
        seed_defaults(engine)
        tasks = []
        if settings.start_worker:
            from phonepilot.runner.worker import worker_loop

            tasks.append(asyncio.create_task(worker_loop(app.state), name="worker"))
            logger.info("worker 已启动")
        if settings.start_scheduler:
            from phonepilot.scheduler.service import scheduler_loop

            tasks.append(asyncio.create_task(scheduler_loop(app.state), name="scheduler"))
            logger.info("scheduler 已启动")
        logger.info("PhonePilot %s 就绪 (db=%s, backend=%s)", __version__, engine.dialect.name, settings.device_backend)
        try:
            yield
        finally:
            for t in tasks:
                t.cancel()
            for t in tasks:
                try:
                    await t
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass

    app = FastAPI(
        title=APP_NAME,
        version=__version__,
        description="自部署 Android 自动化平台：自然语言驱动 ADB、定时任务、工作流、多设备、审批与审计。",
        lifespan=lifespan,
    )

    # 依赖注入的共享状态：客户端网关 + 路由后端（本地 adb / 客户端中继）
    local_backend = build_backend(settings.device_backend, settings.adb_path)
    vault = Vault(settings.data_dir, os.environ.get("PHONEPILOT_MASTER_KEY"))
    gateway = ClientGateway(sessionmaker, vault, settings.secret_key)
    backend = RoutingBackend(local_backend, gateway)
    manager = DeviceManager(backend)
    hub = EventHub()
    state = EngineState(
        settings=settings, sessionmaker=sessionmaker, backend=backend,
        manager=manager, hub=hub, env_settings=settings,
    )
    # 兼容字段（部分模块直接访问 state.env_settings / state.sessionmaker）
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = sessionmaker
    app.state.backend = backend
    app.state.local_backend = local_backend
    app.state.client_gateway = gateway
    app.state.vault = vault
    app.state.manager = manager
    app.state.hub = hub
    app.state.env_settings = settings
    app.state.pp_state = state
    app.state.limiter = __import__("phonepilot.api.deps", fromlist=["RateLimiter"]).RateLimiter(
        settings.rate_limit_per_minute
    )

    # CORS
    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=origins, allow_credentials=True,
            allow_methods=["*"], allow_headers=["*"],
        )

    # 限流中间件（按用户名或 IP）
    @app.middleware("http")
    async def rate_limit_middleware(request: Request, call_next):
        # 健康检查/静态资源/登录不限流
        path = request.url.path
        if path.startswith(("/api/v1/health", "/artifacts", "/static")) or path == "/" or "." in path.rsplit("/", 1)[-1]:
            return await call_next(request)
        if settings.rate_limit_per_minute > 0 and path.startswith("/api/"):
            auth = request.headers.get("Authorization", "")
            key = auth[7:20] if auth.startswith("Bearer ") else (request.client.host if request.client else "anon")
            try:
                app.state.limiter.check(key)
            except AppError as e:
                return JSONResponse(
                    status_code=429,
                    content={"error": {"code": e.code, "message": e.message, "details": {}}},
                )
        return await call_next(request)

    # 统一错误格式
    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "VALIDATION_ERROR", "message": mask_secrets(str(exc.errors()[:3])), "details": {}}},
        )

    @app.exception_handler(Exception)
    async def fallback_handler(request: Request, exc: Exception):
        logger.exception("未处理异常: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "INTERNAL_ERROR", "message": f"服务器内部错误: {exc}", "details": {}}},
        )

    # 健康检查
    @app.get("/api/v1/health", tags=["meta"])
    async def health():
        import shutil

        return {
            "status": "ok",
            "version": __version__,
            "device_backend": settings.device_backend,
            "adb_available": shutil.which(settings.adb_path) is not None,
            "database": engine.dialect.name,
        }

    app.include_router(api_router)

    # 前端静态文件
    static_dir = settings.static_dir or _detect_static_dir()
    if static_dir and os.path.isdir(static_dir):
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
        logger.info("前端静态文件目录: %s", static_dir)
    else:
        @app.get("/", include_in_schema=False)
        async def root():
            return {
                "app": APP_NAME, "version": __version__,
                "docs": "/docs", "api": "/api/v1/health",
                "hint": "未找到前端静态文件，可运行 cd frontend && npm run build，或使用 Docker 镜像",
            }

    return app


def _detect_static_dir() -> str:
    """探测前端构建产物目录。"""
    candidates = [
        os.environ.get("PHONEPILOT_STATIC_DIR", ""),
        "/app/static",
        os.path.join(os.getcwd(), "frontend", "dist"),
        os.path.join(os.getcwd(), "static"),
    ]
    for c in candidates:
        if c and os.path.isdir(os.path.join(c, "assets")) or (c and os.path.isfile(os.path.join(c, "index.html"))):
            return c
    return ""
