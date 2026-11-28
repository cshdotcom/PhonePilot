"""核心工具：时间、错误、事件总线、审计、分页等。"""

from __future__ import annotations

import asyncio
import json
import re
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Iterator

from sqlalchemy.orm import Session


# ---------------- 错误 ----------------
class AppError(Exception):
    """业务错误：统一错误码 + HTTP 状态。"""

    def __init__(self, code: str, message: str, status_code: int = 400, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


def utcnow() -> datetime:
    """统一使用无时区信息的 UTC 时间（SQLite/MySQL 兼容）。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", ""))


# ---------------- 设备错误码（见 docs/architecture.md） ----------------
DEVICE_ERROR_CODES = {
    "DEVICE_OFFLINE": "设备离线或未连接",
    "UNAUTHORIZED": "设备未授权 USB 调试",
    "ADB_MISSING": "宿主机未安装 adb 命令",
    "NO_SPACE": "设备存储空间不足",
    "APP_CRASH": "目标应用崩溃",
    "ANR": "目标应用无响应",
    "SCREEN_LOCKED": "设备屏幕已锁定",
    "TIMEOUT": "操作超时",
    "ACTION_FAILED": "动作执行失败",
    "UI_CHANGED": "界面在操作期间发生变化",
    "ELEMENT_NOT_FOUND": "未在当前界面找到目标元素",
}


# ---------------- 屏幕坐标/文本工具 ----------------
def parse_bounds(bounds: str) -> tuple[int, int, int, int] | None:
    """解析 uiautomator 的 bounds="[x1,y1][x2,y2]"。"""
    m = re.findall(r"\[(\d+),(\d+)\]", bounds or "")
    if len(m) >= 2:
        x1, y1 = int(m[0][0]), int(m[0][1])
        x2, y2 = int(m[1][0]), int(m[1][1])
        return x1, y1, x2, y2
    return None


def bounds_center(b: tuple[int, int, int, int]) -> tuple[int, int]:
    return (b[0] + b[2]) // 2, (b[1] + b[3]) // 2


def screen_hash(png: bytes) -> str:
    import hashlib

    return hashlib.sha1(png or b"").hexdigest()[:16]


def mask_secrets(text: str) -> str:
    """日志脱敏：隐藏常见的密钥/令牌形态。"""
    patterns = [
        (re.compile(r"(sk-[A-Za-z0-9]{8})[A-Za-z0-9-]+"), r"\1***"),
        (re.compile(r"(Bearer\s+)[^\s]+"), r"\1***"),
        (re.compile(r"(ghp_[A-Za-z0-9]{4})[A-Za-z0-9]+"), r"\1***"),
        (re.compile(r"(ppk_[A-Za-z0-9]{4})[A-Za-z0-9_-]+"), r"\1***"),
    ]
    for pat, rep in patterns:
        text = pat.sub(rep, text)
    return text


def json_dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def shquote(s: str) -> str:
    """为 adb shell 的设备端 shell 加单引号。"""
    return "'" + s.replace("'", "'\\''") + "'"


def escape_input_text(s: str) -> str:
    """`input text` 参数转义：空格用 %s，转义引号与特殊字符。"""
    s = s.replace("%", "\\%").replace("'", "\\'").replace('"', '\\"').replace(" ", "%s")
    return s


# ---------------- 事件总线（SSE） ----------------
class EventHub:
    """进程内 run 事件广播；跨进程部署时以轮询 SSE 兜底。"""

    def __init__(self) -> None:
        self._subs: dict[int, set[asyncio.Queue]] = defaultdict(set)
        self._history: dict[int, deque] = defaultdict(lambda: deque(maxlen=200))
        self._lock = asyncio.Lock()

    async def subscribe(self, run_id: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        async with self._lock:
            self._subs[run_id].add(q)
            for item in list(self._history[run_id]):
                q.put_nowait(item)
        return q

    async def unsubscribe(self, run_id: int, q: asyncio.Queue) -> None:
        async with self._lock:
            self._subs[run_id].discard(q)

    def publish(self, run_id: int, payload: dict) -> None:
        payload = dict(payload)
        payload.setdefault("ts", utcnow().isoformat())
        self._history[run_id].append(payload)
        for q in list(self._subs.get(run_id, ())):
            try:
                q.put_nowait(payload)
            except Exception:  # noqa: BLE001
                pass


def iter_pages(items: list, per: int) -> Iterator[list]:
    for i in range(0, len(items), per):
        yield items[i : i + per]


# ---------------- 审计 ----------------
def audit_log(
    db: Session,
    user_id: int | None,
    username: str,
    action: str,
    target_type: str,
    target_id: str | int | None = None,
    detail: dict | None = None,
    ip: str | None = None,
) -> None:
    """记录审计日志（写操作与敏感动作统一调用）。"""
    from phonepilot.models import AuditLog

    db.add(
        AuditLog(
            user_id=user_id,
            username=username,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            detail=mask_secrets(json_dumps(detail or {})),
            ip=ip,
            created_at=utcnow(),
        )
    )
    db.commit()
