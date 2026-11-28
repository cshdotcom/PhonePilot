"""全局配置：环境变量(.env) > 数据库 settings > 代码默认值。

数据库可覆盖的运行时配置见 settings_service.EFFECTIVE_KEYS。
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PHONEPILOT_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "PhonePilot"
    version: str = "1.1.0"

    # 服务器
    host: str = "127.0.0.1"
    port: int = 8000
    session_ttl_hours: int = 72
    cors_origins: str = ""
    rate_limit_per_minute: int = 240

    # 安全
    secret_key: str = "please-change-me"

    # 数据库与存储
    database_url: str = "sqlite:///./data/phonepilot.db"
    data_dir: str = "./data"
    artifacts_dir: str = "./data/artifacts"
    uploads_dir: str = "./data/uploads"
    static_dir: str = ""

    # 设备
    device_backend: str = "adb"  # adb | mock
    adb_path: str = "adb"
    device_poll_seconds: int = 20

    # LLM 默认值（可被 Web UI 中的数据库设置覆盖；此处 env 非空时优先级最高）
    llm_provider: str = "openai"  # openai | anthropic | mock
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_vision_model: str = ""
    llm_timeout_seconds: float = 60.0
    llm_max_tokens: int = 1024

    # Agent
    agent_max_steps: int = 15
    agent_step_timeout: float = 30.0
    agent_budget_tokens: int = 200000
    approval_timeout_seconds: int = 600

    # 进程模式
    start_worker: bool = True
    start_scheduler: bool = True
    worker_poll_seconds: float = 1.5
    scheduler_tick_seconds: float = 10.0
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
