"""Pydantic 请求/响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


# ---------------- 认证 ----------------
class SetupRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    seed_examples: bool = True


class LoginRequest(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    role: str
    is_active: bool
    created_at: datetime | None = None
    last_login_at: datetime | None = None


class UserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["admin", "operator", "viewer"] = "operator"


class UserUpdate(BaseModel):
    role: Literal["admin", "operator", "viewer"] | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    scopes: str = ""
    expires_days: int | None = None


class ApiKeyOut(BaseModel):
    id: int
    name: str
    key_prefix: str
    scopes: str
    revoked: bool
    last_used_at: datetime | None = None
    expires_at: datetime | None = None
    created_at: datetime | None = None


# ---------------- 设备 ----------------
class DeviceConnectRequest(BaseModel):
    """USB 直连时 serial 已存在则刷新；TCP 需 host:port。"""
    serial: str = Field(min_length=1, max_length=128)


class DevicePairRequest(BaseModel):
    host: str
    port: int
    code: str


class DeviceUpdate(BaseModel):
    name: str | None = None
    group_id: int | None = None
    tags: list[str] | None = None
    notes: str | None = None


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = ""


class ShellRequest(BaseModel):
    command: str = Field(min_length=1, max_length=2048)


class ManualTapRequest(BaseModel):
    x: int
    y: int


class ManualTypeRequest(BaseModel):
    text: str = Field(max_length=2000)
    enter: bool = False


# ---------------- 任务 ----------------
class TaskCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    type: Literal["nla", "workflow", "macro", "batch"] = "nla"
    definition: dict[str, Any] | None = None
    default_timeout: int = 900
    default_max_steps: int = 15
    priority: int = 5
    model_config = {
        "json_schema_extra": {
            "examples": [
                {"name": "打开设置", "type": "nla", "definition": {"prompt": "打开系统设置应用"}},
                {
                    "name": "截图工作流", "type": "workflow",
                    "definition": {"steps": [{"id": "s1", "type": "screenshot", "args": {}}]},
                },
            ]
        }
    }


class TaskUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    type: Literal["nla", "workflow", "macro", "batch"] | None = None
    definition: dict[str, Any] | None = None
    default_timeout: int | None = None
    default_max_steps: int | None = None
    priority: int | None = None
    enabled: bool | None = None


class RunTaskRequest(BaseModel):
    device_id: int | None = None
    input: dict[str, Any] | None = None
    dry_run: bool = False
    model_config = {"json_schema_extra": {"examples": [{"device_id": 1}]}}


# ---------------- 运行 ----------------
class RunOut(BaseModel):
    id: int
    task_id: int
    device_id: int | None
    status: str
    trigger_type: str
    priority: int
    error_code: str = ""
    error_message: str = ""
    summary: str = ""
    tokens: int = 0
    cost: float = 0.0
    parent_run_id: int | None = None
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class StepOut(BaseModel):
    id: int
    run_id: int
    index: int
    thought: str = ""
    action: str = ""
    action_args: dict[str, Any] | None = None
    action_result: dict[str, Any] | None = None
    observation: dict[str, Any] | None = None
    status: str = "ok"
    screenshot_path: str = ""
    latency_ms: int = 0
    model: str = ""
    tokens: int = 0
    created_at: datetime | None = None


# ---------------- 调度 ----------------
class ScheduleCreate(BaseModel):
    name: str = ""
    task_id: int
    cron: str = ""
    run_at: datetime | None = None
    interval_seconds: int = 0
    timezone: str = "Asia/Shanghai"
    enabled: bool = True
    misfire_policy: Literal["skip", "fire_once", "fire_all"] = "skip"
    concurrency_policy: Literal["skip", "queue", "replace", "allow"] = "skip"
    model_config = {
        "json_schema_extra": {"examples": [{"task_id": 1, "cron": "0 8 * * *", "timezone": "Asia/Shanghai"}]}
    }


class ScheduleUpdate(BaseModel):
    name: str | None = None
    cron: str | None = None
    timezone: str | None = None
    enabled: bool | None = None
    misfire_policy: Literal["skip", "fire_once", "fire_all"] | None = None
    concurrency_policy: Literal["skip", "queue", "replace", "allow"] | None = None


# ---------------- 审批 ----------------
class ApprovalDecision(BaseModel):
    reason: str = ""


# ---------------- 设置 ----------------
class SettingsUpdate(BaseModel):
    values: dict[str, Any]


class AppCardIn(BaseModel):
    package_name: str = Field(min_length=1, max_length=128)
    app_name: str = ""
    notes: str = ""
    tips: str = ""
    selectors: dict[str, Any] | None = None


class PromptIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    template: str = Field(min_length=1)
    model_hint: str = ""
    model_config = {"json_schema_extra": {"examples": [{"name": "agent-system", "template": "..."}]}}


class WebhookIn(BaseModel):
    name: str = ""
    url: str = Field(min_length=4, max_length=512)
    secret: str = ""
    events: list[str] = ["run.finished"]
    enabled: bool = True


# ---------------- 客户端（全平台桌面客户端） ----------------
class ClientRegisterRequest(BaseModel):
    """客户端绑定注册：登录用户身份调用，返回一次性明文 secret。"""

    uid: str = Field(min_length=8, max_length=64)
    name: str = Field(default="", max_length=128)
    platform: Literal["windows", "macos", "linux"] = "windows"
    hostname: str = Field(default="", max_length=128)
    app_version: str = Field(default="", max_length=32)
    mode: Literal["cloud", "local", "sync"] = "local"


class ClientAIConfig(BaseModel):
    provider: str = "openai"
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini"
    max_tokens: int = Field(default=1024, ge=64, le=32000)
    timeout_seconds: int = Field(default=60, ge=5, le=300)


class ClientDataConfig(BaseModel):
    """云端对客户端的数据策略（脱敏与同步在客户端执行，服务端纵深防御）。"""

    sync_tasks: bool = True
    sync_runs: bool = True
    sync_devices: bool = True
    retention_days: int = Field(default=30, ge=1, le=3650)
    allow_remote_screenshot: bool = True
    allow_remote_control: bool = True


class ClientConfigSpec(BaseModel):
    """下发给客户端的完整配置（AI + 数据策略）。api_key 传空或 "__keep__" 表示保留原值。"""

    ai: ClientAIConfig = Field(default_factory=ClientAIConfig)
    data: ClientDataConfig = Field(default_factory=ClientDataConfig)


class ClientUpdateFields(BaseModel):
    name: str | None = Field(default=None, max_length=128)
    allow_remote_control: bool | None = None
    allow_config_push: bool | None = None
    tags: list[str] | None = None


class ClientCommandRequest(BaseModel):
    """向在线客户端转发控制命令（设备操控 / 远程执行）。"""

    action: str = Field(min_length=1, max_length=64)
    args: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=30.0, ge=1, le=180)


class ClientBatchConfigRequest(BaseModel):
    client_ids: list[int] = Field(min_length=1, max_length=200)
    config: ClientConfigSpec


# ---------------- 通用 ----------------
class Page(BaseModel):
    items: list[Any]
    next_cursor: int | None = None


class OKResponse(BaseModel):
    ok: bool = True
    message: str = ""
    model_config = {"json_schema_extra": {"examples": [{"ok": True, "message": "done"}]}}
