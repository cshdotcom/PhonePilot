"""数据脱敏引擎：客户端同步到服务端的数据在入库前统一脱敏。

规则分两层：
1. 键名脱敏：命中敏感键名（imei/serial/phone/api_key...）的字段做整值遮蔽，
   保留少量前后缀便于排障；
2. 文本脱敏：自由文本中的手机号 / 邮箱 / IMEI / IPv4 / MAC 做正则遮蔽。

客户端（TS 实现 src/shared/desensitize.ts）与服务端保持同一套规则；
服务端入库前会再执行一次脱敏（纵深防御），并以 AES-GCM 加密落库。
注意：设备序列号属于控制面标识（用于路由命令），保留在 devices 表；
同步数据面（runs/tasks/events）中的序列号同样会被遮蔽。
"""

from __future__ import annotations

import re
from typing import Any

# ---------------- 规则 ----------------
SENSITIVE_KEY_RE = re.compile(
    r"(imei|meid|imsi|iccid|android_?id|serial|mac|phone|mobile|tel"
    r"|email|ip(_?addr)?|api_?key|token|secret|password|credential"
    r"|latitude|longitude|coords?|location|address|bearer)",
    re.IGNORECASE,
)

_KEEP_PREFIX = 3
_KEEP_SUFFIX = 2

RE_PHONE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
RE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
RE_IMEI = re.compile(r"(?<!\d)(\d{15})(?!\d)")
RE_IPV4 = re.compile(r"(?<!\d)(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?!\d)")
RE_MAC = re.compile(r"(?<![0-9A-Fa-f])([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})(?![0-9A-Fa-f])")


# ---------------- 单值遮蔽 ----------------
def mask_phone(v: str) -> str:
    return f"{v[:3]}****{v[-4:]}" if len(v) >= 8 else "***"


def mask_email(v: str) -> str:
    name, _, domain = v.partition("@")
    if not domain:
        return "***"
    return f"{(name[:1] or '*')}***@{domain}"


def mask_imei(v: str) -> str:
    return f"{v[:6]}*******{v[-2:]}" if len(v) >= 8 else "***"


def mask_ipv4(v: str) -> str:
    parts = v.split(".")
    return ".".join(parts[:3]) + ".***"


def mask_mac(v: str) -> str:
    parts = v.split(":")
    return ":".join(parts[:2] + ["**"] * (len(parts) - 2))


def mask_value(v: str) -> str:
    """敏感键命中的整值遮蔽：保留头尾少量字符。"""
    if len(v) <= 4:
        return "***"
    head = v[:_KEEP_PREFIX]
    tail = v[-_KEEP_SUFFIX:] if len(v) > _KEEP_PREFIX + _KEEP_SUFFIX else ""
    return f"{head}***{tail}"


def mask_api_key(v: str) -> str:
    """AI API Key 的 UI 展示形态。"""
    if not v:
        return ""
    if len(v) <= 10:
        return "***"
    return f"{v[:6]}***{v[-4:]}"


# ---------------- 文本脱敏 ----------------
def desensitize_text(text: str) -> str:
    text = RE_IMEI.sub(lambda m: mask_imei(m.group(1)), text)
    text = RE_PHONE.sub(lambda m: mask_phone(m.group(1)), text)
    text = RE_EMAIL.sub(lambda m: mask_email(m.group(0)), text)
    text = RE_MAC.sub(lambda m: mask_mac(m.group(1)), text)
    text = RE_IPV4.sub(lambda m: mask_ipv4(m.group(1)), text)
    return text


# 键名 → 专用遮蔽函数（未命中的敏感键走通用 mask_value）
_KEY_MASKERS: list[tuple[re.Pattern, object]] = [
    (re.compile(r"(phone|mobile|tel)", re.IGNORECASE), mask_phone),
    (re.compile(r"email", re.IGNORECASE), mask_email),
    (re.compile(r"(imei|meid|imsi|iccid)", re.IGNORECASE), mask_imei),
    (re.compile(r"\bmac\b|mac_?addr", re.IGNORECASE), mask_mac),
    (re.compile(r"\bip\b|ip_?addr", re.IGNORECASE), mask_ipv4),
]


def _mask_by_key(key: str, value: str) -> str:
    for pattern, fn in _KEY_MASKERS:
        if pattern.search(key):
            try:
                return fn(value)
            except Exception:  # noqa: BLE001
                return mask_value(value)
    return mask_value(value)


def is_sensitive_key(key: str) -> bool:
    return bool(SENSITIVE_KEY_RE.search(key))


def desensitize_obj(obj: Any) -> Any:
    """递归脱敏 dict / list / str；其余类型原样返回。"""
    if isinstance(obj, dict):
        out: dict = {}
        for k, v in obj.items():
            if is_sensitive_key(str(k)) and v is not None and not isinstance(v, (dict, list, bool)):
                out[k] = _mask_by_key(str(k), str(v))
            else:
                out[k] = desensitize_obj(v)
        return out
    if isinstance(obj, list):
        return [desensitize_obj(x) for x in obj]
    if isinstance(obj, str):
        return desensitize_text(obj)
    return obj
