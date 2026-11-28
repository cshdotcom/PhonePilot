"""运行时设置：数据库 KV 与环境变量合并（env > DB > 默认）。"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from phonepilot.config import Settings
from phonepilot.models import SettingKV
from phonepilot.security import decrypt_value, encrypt_value

# 环境变量可锁定的键（env 中非空则优先）
ENV_LOCK_KEYS = {
    "llm.provider": "llm_provider",
    "llm.base_url": "llm_base_url",
    "llm.model": "llm_model",
    "llm.vision_model": "llm_vision_model",
    "agent.max_steps": "agent_max_steps",
    "agent.step_timeout": "agent_step_timeout",
    "agent.budget_tokens": "agent_budget_tokens",
    "agent.approval_timeout": "approval_timeout_seconds",
}

SECRET_KEYS = {"llm.api_key_enc"}


class EffectiveSettings:
    """合并后的有效设置（带 source 标记，供 UI 展示）。"""

    def __init__(self, values: dict[str, Any], sources: dict[str, str]):
        self._values = values
        self._sources = sources

    def get(self, key: str, default: Any = None) -> Any:
        return self._values.get(key, default)

    def get_int(self, key: str, default: int) -> int:
        try:
            return int(self._values.get(key, default))
        except (TypeError, ValueError):
            return default

    def get_float(self, key: str, default: float) -> float:
        try:
            return float(self._values.get(key, default))
        except (TypeError, ValueError):
            return default

    def get_bool(self, key: str, default: bool) -> bool:
        v = self._values.get(key, default)
        if isinstance(v, str):
            return v.lower() in ("1", "true", "yes")
        return bool(v)

    def get_str(self, key: str, default: str = "") -> str:
        v = self._values.get(key, default)
        return "" if v is None else str(v)

    def source(self, key: str) -> str:
        return self._sources.get(key, "default")

    def to_dict(self, mask_secrets: bool = True) -> dict:
        out = {}
        for k, v in self._values.items():
            if mask_secrets and k in SECRET_KEYS:
                out[k] = "***已设置***" if v else ""
            else:
                out[k] = v
        return {"values": out, "sources": self._sources}


def load_settings(db: Session, env: Settings) -> EffectiveSettings:
    """读取数据库 KV，并与显式指定的环境配置合并。"""
    rows = db.query(SettingKV).all()
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    for row in rows:
        v = row.value.get("v") if isinstance(row.value, dict) else row.value
        values[row.key] = v
        sources[row.key] = "db"
    # 只有显式指定（构造参数或环境变量）的配置才覆盖数据库，默认值不锁定
    for key, env_field in ENV_LOCK_KEYS.items():
        env_val = getattr(env, env_field, None)
        if env_field in env.model_fields_set and env_val not in (None, "", 0, False):
            values[key] = env_val
            sources[key] = "env"
    return EffectiveSettings(values, sources)


def save_settings(db: Session, updates: dict[str, Any], env: Settings) -> dict[str, str]:
    """保存设置；显式环境变量锁定的键拒绝修改；敏感键加密存储。"""
    rejected: dict[str, str] = {}
    for key, value in updates.items():
        env_field = ENV_LOCK_KEYS.get(key)
        if env_field and env_field in env.model_fields_set:
            rejected[key] = "该键由环境变量 PHONEPILOT_* 显式指定，无法在界面修改"
            continue
        if not key:
            continue
        stored = value
        if key in SECRET_KEYS and isinstance(value, str) and value and "已设置" not in value:
            stored = encrypt_value(env.secret_key, value)
        elif key in SECRET_KEYS:
            # 空串或掩码占位（不修改）
            if value == "" :
                stored = ""
            else:
                continue
        row = db.query(SettingKV).filter(SettingKV.key == key).first()
        if row:
            row.value = {"v": stored}
        else:
            db.add(SettingKV(key=key, value={"v": stored}))
    db.commit()
    return rejected


def get_llm_config(eff: EffectiveSettings, env: Settings) -> dict:
    """返回 LLM 网关需要的有效配置（解密 API Key）。"""
    api_key = ""
    enc = eff.get_str("llm.api_key_enc")
    if enc:
        api_key = decrypt_value(env.secret_key, enc)
    if not api_key and env.llm_api_key:
        api_key = env.llm_api_key
    provider = eff.get_str("llm.provider", env.llm_provider) or "openai"
    base_url = eff.get_str("llm.base_url", env.llm_base_url)
    model = eff.get_str("llm.model", env.llm_model)
    vision_model = eff.get_str("llm.vision_model") or model
    return {
        "provider": provider,
        "base_url": base_url,
        "api_key": api_key,
        "model": model,
        "vision_model": vision_model,
        "max_tokens": eff.get_int("llm.max_tokens", env.llm_max_tokens),
        "timeout": eff.get_float("llm.timeout_seconds", env.llm_timeout_seconds),
        "costs": eff.get("llm.costs", {}) or {},
    }
