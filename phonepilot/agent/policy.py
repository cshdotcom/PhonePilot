"""策略引擎：动作白名单 / shell 白名单 / 域名白名单 / 敏感词 / 风险分级。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from phonepilot.core import AppError
from phonepilot.settings_service import EffectiveSettings

# 默认风险分级（可被 settings policy.risk_overrides 覆盖）
DEFAULT_RISK = {
    "install": "high",
    "uninstall": "high",
    "clear_data": "high",
    "shell": "high",
    "revoke_permission": "high",
    "grant_permission": "medium",
    "type": "medium",
    "open_url": "medium",
    "launch": "low",
    "stop_app": "medium",
    "tap": "low",
    "longpress": "low",
    "swipe": "low",
    "scroll": "low",
    "keyevent": "low",
    "back": "low",
    "home": "low",
    "recents": "low",
    "screenshot": "low",
    "read_screen": "low",
    "extract": "low",
    "assert": "low",
    "find_and_tap": "low",
    "wait": "low",
    "clipboard": "low",
    "pm_list": "low",
}

HIGH_RISK_ACTIONS = {a for a, r in DEFAULT_RISK.items() if r == "high"}


@dataclass
class Assessment:
    level: str  # allow | approve | block
    risk: str  # low | medium | high
    reason: str = ""


class PolicyEngine:
    def __init__(self, eff: EffectiveSettings):
        self.eff = eff
        self.allowed_actions: set[str] = set(eff.get("policy.allowed_actions", []) or [])
        self.shell_whitelist: list[str] = [str(x).lower() for x in (eff.get("policy.shell_whitelist", []) or [])]
        self.allow_any_shell: bool = bool(eff.get("policy.allow_any_shell", False))
        self.url_whitelist: list[str] = [str(x).lower() for x in (eff.get("policy.url_whitelist", []) or [])]
        self.sensitive_keywords: list[str] = [str(x) for x in (eff.get("policy.sensitive_keywords", []) or [])]
        self.risk_overrides: dict[str, str] = dict(eff.get("policy.risk_overrides", {}) or {})

    def action_risk(self, action: str, args: dict[str, Any] | None = None) -> str:
        """计算动作风险等级。"""
        args = args or {}
        risk = self.risk_overrides.get(action) or DEFAULT_RISK.get(action, "medium")
        # 敏感词升级：输入内容包含敏感关键词 → high（人工审批）
        if action in ("type", "extract") and isinstance(args.get("text"), str):
            text = args["text"]
            if any(kw.lower() in text.lower() for kw in self.sensitive_keywords):
                return "high"
        return risk

    def assess(self, action: str, args: dict[str, Any] | None = None) -> Assessment:
        args = args or {}
        if action in ("done", "human_takeover", "wait", "log"):
            return Assessment("allow", "low")
        # 1) 动作白名单
        if action not in self.allowed_actions:
            return Assessment("block", "high", f"动作 {action} 不在白名单内，已拒绝")
        # 2) shell 白名单
        if action == "shell":
            cmd = str(args.get("command", "")).strip()
            lowered = cmd.lower()
            matched = any(lowered.startswith(p) or lowered == p.strip() for p in self.shell_whitelist)
            if not matched:
                if self.allow_any_shell:
                    return Assessment("approve", "high", f"任意 shell 已开启，但该命令仍需人工审批: {cmd[:80]}")
                return Assessment("block", "high", f"shell 命令不在白名单内: {cmd[:80]}")
            return Assessment("allow", "medium", "白名单 shell")
        # 3) URL 域名白名单
        if action == "open_url":
            url = str(args.get("url", "")).lower()
            if self.url_whitelist:
                if not any(url.startswith("http://" + d) or url.startswith("https://" + d) for d in self.url_whitelist):
                    return Assessment("block", "high", f"URL 域名不在白名单内: {url[:80]}")
        # 4) 风险分级
        risk = self.action_risk(action, args)
        if risk == "high":
            return Assessment("approve", risk, f"高风险动作 {action} 需要人工审批")
        return Assessment("allow", risk)

    def assert_allowed_for_admin_shell(self, command: str) -> None:
        """管理员手动 shell 也必须过白名单（除非开启 allow_any_shell + 二次确认已由 UI 完成）。"""
        lowered = command.strip().lower()
        matched = any(lowered.startswith(p) or lowered == p.strip() for p in self.shell_whitelist)
        if not (matched or self.allow_any_shell):
            raise AppError(
                "SHELL_BLOCKED",
                f"命令不在白名单内：{command[:80]}（可在设置中调整 policy.shell_whitelist 或开启 allow_any_shell）",
                403,
            )
