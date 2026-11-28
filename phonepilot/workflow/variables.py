"""变量模板：{{device.name}} {{run.id}} {{steps.x.data.y}} {{vars.x}} {{env.X}} {{secrets.X}}"""

from __future__ import annotations

import os
import re
from typing import Any

from phonepilot.core import AppError
from phonepilot.settings_service import EffectiveSettings

VAR_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.\-]+)\s*\}\}")


class VariableContext:
    def __init__(self, device=None, run=None, steps: dict[str, dict] | None = None, base_vars: dict | None = None):
        self.device = device
        self.run = run
        self.steps = steps or {}
        self.vars: dict[str, Any] = dict(base_vars or {})
        self.secrets: dict[str, Any] = {}

    def load_secrets(self, eff: EffectiveSettings) -> None:
        """secrets.X 从数据库设置中读取 secret.* 键。"""
        for key, value in eff._values.items():  # noqa: SLF001
            if key.startswith("secret."):
                self.secrets[key[len("secret."):]] = value

    def resolve(self, text: Any) -> Any:
        """递归解析字符串/字典/列表中的 {{...}}。dict/list 原样返回新结构。"""
        if isinstance(text, str):
            return self._resolve_str(text)
        if isinstance(text, dict):
            return {k: self.resolve(v) for k, v in text.items()}
        if isinstance(text, list):
            return [self.resolve(v) for v in text]
        return text

    def _resolve_str(self, text: str) -> str:
        def repl(m: re.Match) -> str:
            path = m.group(1)
            value = self._lookup(path)
            return "" if value is None else str(value)

        return VAR_RE.sub(repl, text)

    def _lookup(self, path: str) -> Any:
        parts = path.split(".")
        root = parts[0]
        rest = parts[1:]
        if root == "device" and self.device is not None:
            obj: Any = self.device
        elif root == "run" and self.run is not None:
            obj = self.run
        elif root in ("vars", "variables"):
            obj = self.vars
            rest = parts[1:]
        elif root == "steps":
            obj = self.steps
        elif root == "env":
            name = ".".join(rest)
            return os.environ.get(name)
        elif root == "secrets":
            name = ".".join(rest)
            return self.secrets.get(name)
        else:
            # 兼容裸变量名
            if root in self.vars:
                return self.vars[root]
            raise AppError("VAR_NOT_FOUND", f"未知变量: {path}", 400)
        for key in rest:
            if isinstance(obj, dict):
                obj = obj.get(key)
            elif hasattr(obj, key):
                obj = getattr(obj, key)
            else:
                return None
        return obj


def compare_values(left: Any, op: str, right: Any) -> bool:
    """条件比较。"""
    try:
        if op in ("eq", "==", "="):
            return str(left) == str(right)
        if op in ("ne", "!="):
            return str(left) != str(right)
        if op == "contains":
            return str(right) in str(left)
        if op == "not_contains":
            return str(right) not in str(left)
        if op == "gt":
            return float(left) > float(right)
        if op == "lt":
            return float(left) < float(right)
        if op == "gte":
            return float(left) >= float(right)
        if op == "lte":
            return float(left) <= float(right)
    except (TypeError, ValueError):
        return False
    raise AppError("INVALID_CONDITION", f"未知比较操作: {op}", 400)
