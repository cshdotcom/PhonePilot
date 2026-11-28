"""动作集：注册表 + Pydantic 参数校验 + 执行器。

Agent 与工作流共用这套底层动作；所有设备操作通过 DeviceBackend。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, Field, model_validator

from phonepilot.core import AppError
from phonepilot.device.base import Observation


# ---------------- 参数模型 ----------------
class LaunchArgs(BaseModel):
    package: str = Field(min_length=3, max_length=256)


class StopAppArgs(BaseModel):
    package: str = Field(min_length=3, max_length=256)


class InstallArgs(BaseModel):
    file: str = Field(min_length=1, max_length=256, description="uploads 目录中的 APK 文件名")


class PackageArgs(BaseModel):
    package: str = Field(min_length=3, max_length=256)


class PermissionArgs(BaseModel):
    package: str = Field(min_length=3, max_length=256)
    permission: str = Field(min_length=3, max_length=256)


class TapArgs(BaseModel):
    x: int | None = None
    y: int | None = None
    text: str = ""
    desc: str = ""
    rid: str = ""
    contains: bool = True

    @model_validator(mode="after")
    def check(self):
        if self.x is None and not (self.text or self.desc or self.rid):
            raise ValueError("tap 需要 x/y 坐标或 text/desc/rid 选择器")
        return self


class LongpressArgs(TapArgs):
    duration_ms: int = Field(default=800, ge=100, le=5000)


class SwipeArgs(BaseModel):
    x1: int
    y1: int
    x2: int
    y2: int
    duration_ms: int = Field(default=300, ge=50, le=3000)


class ScrollArgs(BaseModel):
    direction: str = "down"  # up | down | left | right
    times: int = Field(default=1, ge=1, le=10)


class TypeArgs(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    enter: bool = False
    element_text: str = ""  # 可选：先点击的输入框


class KeyeventArgs(BaseModel):
    code: str = Field(min_length=1, max_length=32)


class OpenUrlArgs(BaseModel):
    url: str = Field(min_length=4, max_length=2048)


class WaitArgs(BaseModel):
    seconds: float = Field(default=1, ge=0.1, le=30)


class AssertArgs(BaseModel):
    type: str = "screen_contains"  # screen_contains | screen_not_contains | element_exists
    value: str = Field(min_length=1, max_length=512)


class ExtractArgs(BaseModel):
    pattern: str = Field(min_length=1, max_length=256)
    into: str = ""
    group: int = 0


class ShellArgs(BaseModel):
    command: str = Field(min_length=1, max_length=2048)


class DoneArgs(BaseModel):
    summary: str = ""


class TakeoverArgs(BaseModel):
    reason: str = ""


class ClipboardArgs(BaseModel):
    action: str = "read"  # read（P0 仅提示）
    text: str = ""


ARGS_MODELS: dict[str, type[BaseModel]] = {
    "launch": LaunchArgs,
    "stop_app": StopAppArgs,
    "install": InstallArgs,
    "uninstall": PackageArgs,
    "clear_data": PackageArgs,
    "grant_permission": PermissionArgs,
    "revoke_permission": PermissionArgs,
    "tap": TapArgs,
    "find_and_tap": TapArgs,
    "longpress": LongpressArgs,
    "swipe": SwipeArgs,
    "scroll": ScrollArgs,
    "type": TypeArgs,
    "keyevent": KeyeventArgs,
    "open_url": OpenUrlArgs,
    "wait": WaitArgs,
    "assert": AssertArgs,
    "extract": ExtractArgs,
    "screenshot": type("ScreenshotArgs", (BaseModel,), {}),
    "read_screen": type("ReadScreenArgs", (BaseModel,), {}),
    "back": type("BackArgs", (BaseModel,), {}),
    "home": type("HomeArgs", (BaseModel,), {}),
    "recents": type("RecentsArgs", (BaseModel,), {}),
    "shell": ShellArgs,
    "done": DoneArgs,
    "human_takeover": TakeoverArgs,
    "clipboard": ClipboardArgs,
}

# 不需要设备参数校验的快捷动作
SIMPLE_ACTIONS = {"back": "BACK", "home": "HOME", "recents": "RECENTS"}


@dataclass
class ActionContext:
    serial: str
    backend: Any  # DeviceBackend
    observation: Observation
    uploads_dir: str
    dry_run: bool = False
    extra: dict = field(default_factory=dict)


@dataclass
class ActionResult:
    ok: bool = True
    message: str = ""
    data: dict = field(default_factory=dict)


def validate_args(action: str, args: dict[str, Any] | None) -> BaseModel:
    """用 Pydantic 校验动作参数；未注册动作抛错。"""
    model = ARGS_MODELS.get(action)
    if model is None:
        raise AppError("UNKNOWN_ACTION", f"未知动作: {action}", 400)
    try:
        return model(**(args or {}))
    except Exception as e:  # noqa: BLE001
        raise AppError("INVALID_ACTION_ARGS", f"动作 {action} 参数校验失败: {e}", 400) from e


def resolve_tap_target(a: TapArgs, obs: Observation) -> tuple[int, int]:
    """文本/描述/rid → 坐标（取元素中心），并做屏幕范围检查。"""
    if a.x is not None and a.y is not None:
        if not (0 <= a.x < obs.width and 0 <= a.y < obs.height):
            raise AppError(
                "INVALID_ACTION_ARGS",
                f"坐标 ({a.x},{a.y}) 超出屏幕范围 {obs.width}x{obs.height}",
                400,
            )
        return a.x, a.y
    el = obs.find(text=a.text, desc=a.desc, rid=a.rid, contains=a.contains)
    if el is None:
        raise AppError(
            "ELEMENT_NOT_FOUND",
            f"当前界面未找到目标元素（text={a.text!r} desc={a.desc!r} rid={a.rid!r}）",
            400,
        )
    return el.center()


async def _scroll(ctx: ActionContext, a: ScrollArgs) -> ActionResult:
    w, h = ctx.observation.width, ctx.observation.height
    cx, cy = w // 2, h // 2
    span = h // 3
    dirs = {
        "down": (cx, cy - span // 2, cx, cy + span // 2),
        "up": (cx, cy + span // 2, cx, cy - span // 2),
        "left": (cx + span // 2, cy, cx - span // 2, cy),
        "right": (cx - span // 2, cy, cx + span // 2, cy),
    }
    if a.direction not in dirs:
        raise AppError("INVALID_ACTION_ARGS", f"未知滚动方向: {a.direction}", 400)
    for _ in range(a.times):
        await ctx.backend.input_swipe(ctx.serial, *dirs[a.direction], duration_ms=400)
    return ActionResult(message=f"已向 {a.direction} 滚动 {a.times} 次")


async def _install(ctx: ActionContext, a: InstallArgs) -> ActionResult:
    # 防路径穿越：只允许 uploads 目录内的文件名
    name = os.path.basename(a.file)
    path = os.path.join(ctx.uploads_dir, name)
    real = os.path.realpath(path)
    if not real.startswith(os.path.realpath(ctx.uploads_dir)) or not os.path.isfile(real):
        raise AppError("FILE_NOT_FOUND", f"上传目录中不存在 APK: {name}", 404)
    if ctx.dry_run:
        return ActionResult(message=f"[dry-run] 将安装 {name}")
    out = await ctx.backend.pm_install(ctx.serial, real)
    return ActionResult(message=f"安装成功: {name}", data={"output": out})


async def _assert(ctx: ActionContext, a: AssertArgs) -> ActionResult:
    texts = " ".join(ctx.observation.texts())
    if a.type == "screen_contains":
        if a.value not in texts:
            raise AppError("ASSERT_FAILED", f"断言失败：屏幕不包含 {a.value!r}", 400)
        return ActionResult(message=f"断言通过：包含 {a.value!r}")
    if a.type == "screen_not_contains":
        if a.value in texts:
            raise AppError("ASSERT_FAILED", f"断言失败：屏幕包含 {a.value!r}", 400)
        return ActionResult(message=f"断言通过：不包含 {a.value!r}")
    if a.type == "element_exists":
        if ctx.observation.find(text=a.value) is None:
            raise AppError("ASSERT_FAILED", f"断言失败：未找到元素 {a.value!r}", 400)
        return ActionResult(message=f"断言通过：存在元素 {a.value!r}")
    raise AppError("INVALID_ACTION_ARGS", f"未知断言类型: {a.type}", 400)


async def _extract(ctx: ActionContext, a: ExtractArgs) -> ActionResult:
    texts = " ".join(ctx.observation.texts())
    m = re.search(a.pattern, texts)
    if not m:
        raise AppError("EXTRACT_FAILED", f"未匹配到正则: {a.pattern!r}", 400)
    try:
        value = m.group(a.group)
    except IndexError:
        value = m.group(0)
    return ActionResult(message=f"提取成功: {value}", data={"value": value, "into": a.into})


# ---------------- 执行器 ----------------
async def execute_action(action: str, raw_args: dict | None, ctx: ActionContext) -> ActionResult:
    """校验并执行动作。"""
    a: Any = validate_args(action, raw_args)
    b = ctx.backend
    s = ctx.serial

    if ctx.dry_run and action not in ("screenshot", "read_screen", "assert", "extract"):
        return ActionResult(ok=True, message=f"[dry-run] {action} {raw_args}")

    if action == "launch":
        out = await b.am_start_package(s, a.package)
        return ActionResult(message=f"已启动 {a.package}", data={"output": out})
    if action == "stop_app":
        out = await b.stop_app(s, a.package)
        return ActionResult(message=f"已停止 {a.package}", data={"output": out})
    if action == "install":
        return await _install(ctx, a)
    if action == "uninstall":
        out = await b.pm_uninstall(s, a.package)
        return ActionResult(message=f"已卸载 {a.package}", data={"output": out})
    if action == "clear_data":
        out = await b.pm_clear(s, a.package)
        return ActionResult(message=f"已清除 {a.package} 数据", data={"output": out})
    if action == "grant_permission":
        out = await b.pm_grant(s, a.package, a.permission)
        return ActionResult(message=f"已授权 {a.permission}", data={"output": out})
    if action == "revoke_permission":
        out = await b.pm_grant(s, a.package, a.permission)
        return ActionResult(message=f"已回收 {a.permission}", data={"output": out})
    if action in ("tap", "find_and_tap"):
        x, y = resolve_tap_target(a, ctx.observation)
        await b.input_tap(s, x, y)
        return ActionResult(message=f"已点击 ({x},{y})", data={"x": x, "y": y})
    if action == "longpress":
        x, y = resolve_tap_target(a, ctx.observation)
        await b.input_longpress(s, x, y, a.duration_ms)
        return ActionResult(message=f"已长按 ({x},{y})")
    if action == "swipe":
        await b.input_swipe(s, a.x1, a.y1, a.x2, a.y2, a.duration_ms)
        return ActionResult(message=f"已滑动 ({a.x1},{a.y1})->({a.x2},{a.y2})")
    if action == "scroll":
        return await _scroll(ctx, a)
    if action == "type":
        if a.element_text:
            el = ctx.observation.find(text=a.element_text)
            if el is not None:
                await b.input_tap(s, *el.center())
        await b.input_text(s, a.text, enter=a.enter)
        return ActionResult(message=f"已输入文本({len(a.text)}字)", data={"typed": True})
    if action == "keyevent":
        await b.input_keyevent(s, a.code)
        return ActionResult(message=f"已按键 {a.code}")
    if action == "back":
        await b.input_keyevent(s, "BACK")
        return ActionResult(message="返回")
    if action == "home":
        await b.input_keyevent(s, "HOME")
        return ActionResult(message="回到桌面")
    if action == "recents":
        await b.input_keyevent(s, "RECENTS")
        return ActionResult(message="最近任务")
    if action == "open_url":
        out = await b.am_start_url(s, a.url)
        return ActionResult(message=f"已打开 {a.url}", data={"output": out})
    if action == "wait":
        import asyncio

        await asyncio.sleep(a.seconds)
        return ActionResult(message=f"等待 {a.seconds}s")
    if action == "screenshot":
        png = await b.screenshot(s)
        return ActionResult(message="已截图", data={"png": png, "screenshot": True})
    if action == "read_screen":
        return ActionResult(message="读取屏幕", data={"summary": ctx.observation.summary()})
    if action == "assert":
        return await _assert(ctx, a)
    if action == "extract":
        return await _extract(ctx, a)
    if action == "shell":
        code, out = await b.shell(s, a.command)
        return ActionResult(message=f"shell 退出码 {code}", data={"output": out[:2000], "code": code})
    if action == "clipboard":
        return ActionResult(message="剪贴板读取需要 ADB Keyboard 支持", data={"value": ""})
    if action == "done":
        return ActionResult(message=a.summary or "任务完成")
    if action == "human_takeover":
        return ActionResult(message=f"请求人工接管: {a.reason}", data={"takeover": True})
    raise AppError("UNKNOWN_ACTION", f"未知动作: {action}", 400)


AVAILABLE_ACTION_HELP = {
    "launch": "启动应用 {package}",
    "stop_app": "停止应用 {package}",
    "install": "安装 APK {file}（文件需先上传）",
    "uninstall": "卸载应用 {package}",
    "clear_data": "清除应用数据 {package}",
    "grant_permission": "授权 {package, permission}",
    "revoke_permission": "回收权限 {package, permission}",
    "tap": "点击 {x,y} 或 {text/desc/rid}",
    "find_and_tap": "按选择器查找并点击（同 tap 参数）",
    "longpress": "长按（同 tap 参数 + duration_ms）",
    "swipe": "滑动 {x1,y1,x2,y2,duration_ms}",
    "scroll": "滚动 {direction: up/down/left/right, times}",
    "type": "输入文本 {text, enter}（可选 element_text 先点输入框）",
    "keyevent": "按键 {code: HOME/BACK/RECENTS/ENTER/DELETE/数字}",
    "back": "返回键", "home": "桌面键", "recents": "最近任务键",
    "open_url": "打开 URL {url}",
    "wait": "等待 {seconds}",
    "screenshot": "截图并保存",
    "read_screen": "读取当前屏幕文本",
    "assert": "断言 {type: screen_contains/screen_not_contains/element_exists, value}",
    "extract": "正则提取 {pattern, into, group}",
    "shell": "执行受限 shell（白名单）{command}",
    "clipboard": "剪贴板（受限）",
    "done": "完成任务 {summary}",
    "human_takeover": "转人工处理 {reason}",
}

_ = Callable  # 类型占位
