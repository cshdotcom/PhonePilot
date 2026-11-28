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


# ---------------- 通用 ----------------
class Page(BaseModel):
    items: list[Any]
    next_cursor: int | None = None


class OKResponse(BaseModel):
    ok: bool = True
    message: str = ""
    model_config = {"json_schema_extra": {"examples": [{"ok": True, "message": "done"}]}}
