"""设备后端抽象 + UI 树解析。

P0 实现 AdbBackend（adb 命令行）与 MockBackend（测试/演示）；
后续可扩展 Shizuku / iOS / HarmonyOS 适配器。
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class UIElement:
    text: str = ""
    desc: str = ""
    rid: str = ""
    cls: str = ""
    pkg: str = ""
    bounds: tuple[int, int, int, int] = (0, 0, 0, 0)
    clickable: bool = False
    checkable: bool = False
    checked: bool = False
    index: int = 0

    def center(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.bounds
        return (x1 + x2) // 2, (y1 + y2) // 2

    def match(
        self, text: str = "", contains: bool = True, desc: str = "", rid: str = ""
    ) -> bool:
        if text:
            if contains:
                return text in (self.text or "") or text in (self.desc or "")
            return text == (self.text or "") or text == (self.desc or "")
        if desc:
            return desc in (self.desc or "")
        if rid:
            return (self.rid or "").endswith(rid) or rid in (self.rid or "")
        return False

    def to_line(self) -> str:
        x, y = self.center()
        flags = []
        if self.clickable:
            flags.append("可点击")
        if self.checkable:
            flags.append("选中" if self.checked else "未选中")
        return (
            f"[{self.index}] text={self.text!r} desc={self.desc!r} rid={self.rid!r} "
            f"中心=({x},{y}) {'/'.join(flags)}"
        )


@dataclass
class Observation:
    png: Optional[bytes] = None
    width: int = 1080
    height: int = 1920
    elements: list[UIElement] = field(default_factory=list)
    foreground: str = ""
    screen_on: bool = True
    locked: bool = False
    orientation: str = "portrait"

    def texts(self) -> list[str]:
        out = []
        for el in self.elements:
            for t in (el.text, el.desc):
                if t and t not in out:
                    out.append(t)
        return out

    def summary(self, max_lines: int = 60) -> str:
        lines = [f"前台应用: {self.foreground or '未知'}", f"屏幕: {self.width}x{self.height} {self.orientation}"]
        els = [el for el in self.elements if el.text or el.desc or el.rid]
        for el in els[:max_lines]:
            lines.append(el.to_line())
        if len(els) > max_lines:
            lines.append(f"...(共 {len(els)} 个元素，已截断)")
        return "\n".join(lines)

    def find(
        self, text: str = "", desc: str = "", rid: str = "", contains: bool = True
    ) -> Optional[UIElement]:
        for el in self.elements:
            if el.match(text=text, contains=contains, desc=desc, rid=rid):
                return el
        return None


@dataclass
class RawDevice:
    serial: str
    status: str  # online | offline | unauthorized
    model: str = ""
    transport: str = ""


def parse_uiautomator_xml(xml_text: str) -> list[UIElement]:
    """解析 uiautomator dump 的 XML。"""
    # 去掉可能混入的非 XML 前缀行（如 "UI hierarchy dumped to: ..."）
    start = xml_text.find("<?xml")
    if start < 0:
        start = xml_text.find("<hierarchy")
    if start < 0:
        return []
    xml_text = xml_text[start:]
    try:
        root = ET.fromstring(xml_text.encode() if isinstance(xml_text, str) else xml_text)
    except ET.ParseError:
        return []

    from phonepilot.core import parse_bounds

    out: list[UIElement] = []
    idx = 0
    for node in root.iter("node"):
        bounds = parse_bounds(node.attrib.get("bounds", "")) or (0, 0, 0, 0)
        out.append(
            UIElement(
                text=node.attrib.get("text", "") or "",
                desc=node.attrib.get("content-desc", "") or "",
                rid=node.attrib.get("resource-id", "") or "",
                cls=node.attrib.get("class", "") or "",
                pkg=node.attrib.get("package", "") or "",
                bounds=bounds,
                clickable=node.attrib.get("clickable") == "true",
                checkable=node.attrib.get("checkable") == "true",
                checked=node.attrib.get("checked") == "true",
                index=idx,
            )
        )
        idx += 1
    return out


class DeviceBackend(ABC):
    """设备控制后端抽象接口。"""

    name = "base"

    @abstractmethod
    async def adb_version(self) -> str:
        ...

    @abstractmethod
    async def list_devices(self) -> list[RawDevice]:
        ...

    @abstractmethod
    async def connect_tcp(self, host_port: str) -> str:
        ...

    @abstractmethod
    async def pair(self, host: str, port: int, code: str) -> str:
        ...

    @abstractmethod
    async def get_props(self, serial: str) -> dict:
        ...

    @abstractmethod
    async def observe(self, serial: str) -> Observation:
        ...

    @abstractmethod
    async def screenshot(self, serial: str) -> bytes:
        ...

    @abstractmethod
    async def ui_dump(self, serial: str) -> list[UIElement]:
        ...

    @abstractmethod
    async def input_tap(self, serial: str, x: int, y: int) -> None:
        ...

    @abstractmethod
    async def input_longpress(self, serial: str, x: int, y: int, duration_ms: int = 800) -> None:
        ...

    @abstractmethod
    async def input_swipe(self, serial: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        ...

    @abstractmethod
    async def input_text(self, serial: str, text: str, enter: bool = False) -> None:
        ...

    @abstractmethod
    async def input_keyevent(self, serial: str, code: str) -> None:
        ...

    @abstractmethod
    async def am_start_package(self, serial: str, package: str) -> str:
        ...

    @abstractmethod
    async def am_start_url(self, serial: str, url: str) -> str:
        ...

    @abstractmethod
    async def stop_app(self, serial: str, package: str) -> str:
        ...

    @abstractmethod
    async def pm_install(self, serial: str, apk_path: str) -> str:
        ...

    @abstractmethod
    async def pm_uninstall(self, serial: str, package: str) -> str:
        ...

    @abstractmethod
    async def pm_clear(self, serial: str, package: str) -> str:
        ...

    @abstractmethod
    async def pm_grant(self, serial: str, package: str, permission: str) -> str:
        ...

    @abstractmethod
    async def shell(self, serial: str, command: str) -> tuple[int, str]:
        ...

    @abstractmethod
    async def foreground(self, serial: str) -> str:
        ...

    @abstractmethod
    async def is_screen_locked(self, serial: str) -> bool:
        ...

    @abstractmethod
    async def read_clipboard_hint(self, serial: str) -> str:
        """返回当前默认输入法（用于判断是否支持中文输入）。"""


KEYCODES = {
    "HOME": 3, "BACK": 4, "RECENTS": 187, "ENTER": 66, "DELETE": 67,
    "POWER": 26, "VOLUME_UP": 24, "VOLUME_DOWN": 25, "TAB": 61,
    "ESC": 111, "SPACE": 62, "DPAD_UP": 19, "DPAD_DOWN": 20, "DPAD_LEFT": 21, "DPAD_RIGHT": 22,
}


def map_keyevent(code: str) -> str:
    """KEYCODE 名称或数字 → input keyevent 参数。"""
    code = code.strip().upper()
    if code.startswith("KEYCODE_"):
        code = code[len("KEYCODE_"):]
    if code in KEYCODES:
        return str(KEYCODES[code])
    if re.fullmatch(r"\d+", code):
        return code
    raise ValueError(f"未知按键: {code}")
