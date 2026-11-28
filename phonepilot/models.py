"""SQLAlchemy 数据模型（SQLite / MySQL 双兼容）。

字段一律使用英文；所有 String 均显式长度；时间统一无时区 UTC。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from phonepilot.core import utcnow


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, nullable=False)


# ---------------- 用户与密钥 ----------------
class User(Base, TimestampMixin):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    # admin | operator | viewer
    role: Mapped[str] = mapped_column(String(16), default="admin", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)


class ApiKey(Base, TimestampMixin):
    __tablename__ = "api_keys"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    # 逗号分隔 scope：runs:write,devices:write,admin 等
    scopes: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)


# ---------------- 设备 ----------------
class DeviceGroup(Base, TimestampMixin):
    __tablename__ = "device_groups"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(256), default="", nullable=False)


class Device(Base, TimestampMixin):
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(primary_key=True)
    serial: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    platform: Mapped[str] = mapped_column(String(16), default="android", nullable=False)
    model: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    android_version: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    # usb | tcp | pairing
    connection_type: Mapped[str] = mapped_column(String(16), default="usb", nullable=False)
    # online | offline | unauthorized | adb_missing | busy 之外的状态都算离线
    status: Mapped[str] = mapped_column(String(16), default="offline", nullable=False)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("device_groups.id", ondelete="SET NULL"))
    tags: Mapped[list | None] = mapped_column(JSON(), nullable=True)
    capabilities: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    screen_size: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    # server | client：客户端中继设备（source=client）经网关转发控制
    source: Mapped[str] = mapped_column(String(16), default="server", index=True, nullable=False)
    client_uid: Mapped[str] = mapped_column(String(64), default="", index=True, nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    notes: Mapped[str] = mapped_column(String(512), default="", nullable=False)


# ---------------- 客户端（桌面端 / 全平台客户端） ----------------
class Client(Base, TimestampMixin):
    """已绑定到本服务端的 PhonePilot 客户端（Windows / macOS / Linux）。

    - uid：客户端首次运行时生成的本机唯一 ID；
    - mode：客户端当前配置模式（cloud 云端托管 / local 本地 / sync 同步）；
    - config_enc：云端下发的配置（AI + 数据设置），AES-GCM 加密存储。
    """

    __tablename__ = "clients"
    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # windows | macos | linux
    platform: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    hostname: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    app_version: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    # cloud | local | sync
    mode: Mapped[str] = mapped_column(String(16), default="local", nullable=False)
    # online | offline
    status: Mapped[str] = mapped_column(String(16), default="offline", index=True, nullable=False)
    allow_remote_control: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_config_push: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 客户端绑定密钥哈希（明文 secret 仅注册时返回一次）
    secret_hash: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    # 云端下发的配置（含 AI API Key，AES-GCM 加密存储）
    config_enc: Mapped[str] = mapped_column(Text(), default="", nullable=False)
    config_revision: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    config_updated_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    tags: Mapped[list | None] = mapped_column(JSON(), nullable=True)


class ClientSyncData(Base, TimestampMixin):
    """客户端同步上来的数据：入库前已脱敏（纵深防御再脱敏一次），并以 AES-GCM 加密存储。"""

    __tablename__ = "client_sync_data"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True, nullable=False)
    # run | task | device | event | config_report
    kind: Mapped[str] = mapped_column(String(32), default="event", index=True, nullable=False)
    payload_enc: Mapped[str] = mapped_column(
        Text().with_variant(MEDIUMTEXT(), "mysql"),
        default="",
        nullable=False,
    )
    payload_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), default="", index=True, nullable=False)


# ---------------- 任务 ----------------
class Task(Base, TimestampMixin):
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    # nla | workflow | macro | batch
    type: Mapped[str] = mapped_column(String(16), default="nla", nullable=False)
    definition: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    default_timeout: Mapped[int] = mapped_column(Integer, default=900, nullable=False)
    default_max_steps: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)


class TaskVersion(Base, TimestampMixin):
    __tablename__ = "task_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    definition: Mapped[dict | None] = mapped_column(JSON(), nullable=True)


# ---------------- 运行 ----------------
ACTIVE_RUN_STATUSES = ("queued", "running", "waiting_approval", "paused", "waiting_children")
TERMINAL_RUN_STATUSES = ("succeeded", "failed", "cancelled", "timeout")


class Run(Base, TimestampMixin):
    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    # queued|running|waiting_approval|paused|waiting_children|succeeded|failed|cancelled|timeout
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True, nullable=False)
    # manual | api | schedule | webhook | child
    trigger_type: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)
    input: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    worker_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    error_code: Mapped[str] = mapped_column(String(48), default="", nullable=False)
    error_message: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    summary: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    parent_run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    schedule_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    idempotency_key: Mapped[str] = mapped_column(String(128), default="", index=True, nullable=False)

    task = relationship("Task", lazy="joined")
    device = relationship("Device", lazy="joined")


class RunStep(Base, TimestampMixin):
    __tablename__ = "run_steps"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # 观察摘要（屏幕文本/前台应用等）
    observation: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    thought: Mapped[str] = mapped_column(Text(), default="", nullable=False)
    action: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    action_args: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    action_result: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="ok", nullable=False)
    screenshot_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    ui_tree_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    model: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Artifact(Base, TimestampMixin):
    __tablename__ = "artifacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    # screenshot | ui_tree | video | log | file
    type: Mapped[str] = mapped_column(String(16), default="file", nullable=False)
    path: Mapped[str] = mapped_column(String(512), nullable=False)
    size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)


# ---------------- 调度 ----------------
class Schedule(Base, TimestampMixin):
    __tablename__ = "schedules"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False)
    # cron 表达式；one_time 模式下为空
    cron: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    # one_time 模式的执行时间
    run_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    # cron | interval | one_time
    kind: Mapped[str] = mapped_column(String(16), default="cron", nullable=False)
    interval_seconds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Shanghai", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(), index=True, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    # skip | fire_once | fire_all
    misfire_policy: Mapped[str] = mapped_column(String(16), default="skip", nullable=False)
    # skip | queue | replace | allow
    concurrency_policy: Mapped[str] = mapped_column(String(16), default="skip", nullable=False)
    retry_policy: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    last_error: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


# ---------------- 审批 ----------------
class Approval(Base, TimestampMixin):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    step_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # install|uninstall|clear_data|shell|sensitive_type|...
    risk_type: Mapped[str] = mapped_column(String(32), default="action", nullable=False)
    payload: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    # pending | approved | rejected | expired
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True, nullable=False)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    decided_reason: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)


# ---------------- 应用卡片 / 提示词 ----------------
class AppCard(Base, TimestampMixin):
    __tablename__ = "app_cards"
    id: Mapped[int] = mapped_column(primary_key=True)
    package_name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    app_name: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    notes: Mapped[str] = mapped_column(Text(), default="", nullable=False)
    selectors: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    tips: Mapped[str] = mapped_column(Text(), default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)


class Prompt(Base, TimestampMixin):
    __tablename__ = "prompts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    template: Mapped[str] = mapped_column(Text(), nullable=False)
    model_hint: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    __table_args__ = (Index("ux_prompts_name_version", "name", "version", unique=True),)


# ---------------- 集成 / 审计 / 设置 / 插件 ----------------
class Webhook(Base, TimestampMixin):
    __tablename__ = "webhooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    url: Mapped[str] = mapped_column(String(512), nullable=False)
    secret: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    events: Mapped[list | None] = mapped_column(JSON(), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    last_status: Mapped[str] = mapped_column(String(16), default="", nullable=False)


class AuditLog(Base, TimestampMixin):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    username: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    # 存字符串 JSON（跨库兼容）
    detail: Mapped[str] = mapped_column(Text(), default="{}", nullable=False)
    ip: Mapped[str] = mapped_column(String(64), default="", nullable=False)


class SettingKV(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)


class IdempotencyKey(Base, TimestampMixin):
    __tablename__ = "idempotency_keys"
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer, nullable=False)


class Plugin(Base, TimestampMixin):
    __tablename__ = "plugins"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    version: Mapped[str] = mapped_column(String(16), default="1.0.0", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    config: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
