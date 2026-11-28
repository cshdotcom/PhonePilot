"""Mock 设备后端：无真实设备时的测试 / 演示环境。

支持：
- 预设多台虚拟设备（默认 MOCKA / MOCKB）
- 屏幕按脚本顺序切换：点击 screens[i].expected_tap 指定的文本则前进到下一屏
- 可点击的 checkable 元素点击后翻转选中状态
- 全部动作调用都会记录日志（audit list），便于断言
"""

from __future__ import annotations

import asyncio

from phonepilot.device.base import DeviceBackend, Observation, RawDevice, UIElement

# 全局可编程状态：测试直接 import 后修改
MOCK_DEVICES: list[RawDevice] = [
    RawDevice(serial="MOCKA", status="online", model="Mock Pixel"),
    RawDevice(serial="MOCKB", status="online", model="Mock Xiaomi"),
]

MOCK_ACTIONS: dict[str, list[str]] = {}


class MockScreen:
    def __init__(self, elements: list[UIElement], expected_tap: str = ""):
        self.elements = elements
        self.expected_tap = expected_tap  # 点击该文本才前进


class MockDevice:
    def __init__(self, serial: str):
        self.serial = serial
        self.screens: list[MockScreen] = [
            MockScreen(
                [
                    UIElement(text="Settings", rid="com.android.launcher:id/icon", clickable=True, bounds=(100, 200, 300, 400), index=0),
                    UIElement(text="相机", rid="com.android.launcher:id/icon2", clickable=True, bounds=(100, 500, 300, 700), index=1),
                ],
                expected_tap="Settings",
            )
        ]
        self.screen_index = 0
        self.installed: list[str] = []
        self.uninstalled: list[str] = []
        self.typed: list[str] = []
        self.clipboard = ""

    @property
    def current(self) -> MockScreen:
        if not self.screens:
            self.screens = [MockScreen([])]
        return self.screens[min(self.screen_index, len(self.screens) - 1)]

    def tap_text(self, text: str) -> bool:
        screen = self.current
        for el in screen.elements:
            if text in (el.text, el.desc):
                if el.checkable:
                    el.checked = not el.checked
                if text == screen.expected_tap and self.screen_index < len(self.screens) - 1:
                    self.screen_index += 1
                return True
        return False

    def reset(self) -> None:
        self.screen_index = 0
        self.typed.clear()


# 全局注册表：serial -> MockDevice
MOCK_STATE: dict[str, MockDevice] = {}


def get_mock(serial: str) -> MockDevice:
    if serial not in MOCK_STATE:
        MOCK_STATE[serial] = MockDevice(serial)
    return MOCK_STATE[serial]


def set_screens(serial: str, screens: list[MockScreen]) -> MockDevice:
    dev = get_mock(serial)
    dev.screens = screens
    dev.screen_index = 0
    return dev


def record(serial: str, what: str) -> None:
    MOCK_ACTIONS.setdefault(serial, []).append(what)


def reset_all() -> None:
    global MOCK_DEVICES
    MOCK_DEVICES = [
        RawDevice(serial="MOCKA", status="online", model="Mock Pixel"),
        RawDevice(serial="MOCKB", status="online", model="Mock Xiaomi"),
    ]
    MOCK_ACTIONS.clear()
    MOCK_STATE.clear()


FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"mock-screenshot-payload" * 8


class MockBackend(DeviceBackend):
    name = "mock"

    async def adb_version(self) -> str:
        return "Mock-ADB 1.0"

    async def list_devices(self) -> list[RawDevice]:
        return [RawDevice(serial=d.serial, status=d.status, model=d.model) for d in MOCK_DEVICES]

    async def connect_tcp(self, host_port: str) -> str:
        serial = host_port
        MOCK_DEVICES.append(RawDevice(serial=serial, status="online", model="Mock TCP"))
        return f"connected to {serial}"

    async def pair(self, host: str, port: int, code: str) -> str:
        return "Successfully paired"

    async def get_props(self, serial: str) -> dict:
        return {
            "android_version": "14",
            "model": "Mock Android",
            "screen_size": "1080x1920",
            "density": "420",
            "battery": 88,
            "input_method": "com.android.adbkeyboard/.AdbIME",
        }

    async def screenshot(self, serial: str) -> bytes:
        get_mock(serial)
        record(serial, "screenshot")
        return FAKE_PNG

    async def ui_dump(self, serial: str) -> list[UIElement]:
        return list(get_mock(serial).current.elements)

    async def observe(self, serial: str) -> Observation:
        dev = get_mock(serial)
        record(serial, "observe")
        return Observation(
            png=FAKE_PNG,
            width=1080,
            height=1920,
            elements=list(dev.current.elements),
            foreground="com.android.settings",
            screen_on=True,
            locked=False,
            orientation="portrait",
        )

    async def input_tap(self, serial: str, x: int, y: int) -> None:
        record(serial, f"tap({x},{y})")
        dev = get_mock(serial)
        # 先按坐标找元素（中心点命中），再按 expected 前进
        for el in dev.current.elements:
            ex, ey = el.center()
            if abs(ex - x) <= max(1, (el.bounds[2] - el.bounds[0]) // 2) and abs(ey - y) <= max(1, (el.bounds[3] - el.bounds[1]) // 2):
                if el.checkable:
                    el.checked = not el.checked
                if el.text == dev.current.expected_tap and dev.screen_index < len(dev.screens) - 1:
                    dev.screen_index += 1
                return
        # 未命中任何元素也允许前进（LLM 用文本选择时通过 tap_text 处理）
        if not dev.tap_text(dev.current.expected_tap):
            pass

    async def input_longpress(self, serial: str, x: int, y: int, duration_ms: int = 800) -> None:
        record(serial, f"longpress({x},{y},{duration_ms})")

    async def input_swipe(self, serial: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        record(serial, f"swipe({x1},{y1})->({x2},{y2})")

    async def input_text(self, serial: str, text: str, enter: bool = False) -> None:
        record(serial, f"type({text!r})")
        get_mock(serial).typed.append(text)

    async def input_keyevent(self, serial: str, code: str) -> None:
        record(serial, f"keyevent({code})")

    async def am_start_package(self, serial: str, package: str) -> str:
        record(serial, f"launch({package})")
        return "Success"

    async def am_start_url(self, serial: str, url: str) -> str:
        record(serial, f"open_url({url})")
        return "Success"

    async def stop_app(self, serial: str, package: str) -> str:
        record(serial, f"stop({package})")
        return "Success"

    async def pm_install(self, serial: str, apk_path: str) -> str:
        record(serial, f"install({apk_path})")
        get_mock(serial).installed.append(apk_path)
        return "Success"

    async def pm_uninstall(self, serial: str, package: str) -> str:
        record(serial, f"uninstall({package})")
        get_mock(serial).uninstalled.append(package)
        return "Success"

    async def pm_clear(self, serial: str, package: str) -> str:
        record(serial, f"clear_data({package})")
        return "Success"

    async def pm_grant(self, serial: str, package: str, permission: str) -> str:
        record(serial, f"grant({package},{permission})")
        return "Success"

    async def shell(self, serial: str, command: str) -> tuple[int, str]:
        record(serial, f"shell({command})")
        canned = {
            "getprop ro.build.version.release": "14",
            "wm size": "Physical size: 1080x1920",
            "df /data": "/data 64G 20G 44G 31%",
        }
        if command.startswith("dumpsys battery"):
            return 0, "  level: 88"
        return 0, canned.get(command, "OK")

    async def foreground(self, serial: str) -> str:
        return "com.android.settings"

    async def is_screen_locked(self, serial: str) -> bool:
        return False

    async def read_clipboard_hint(self, serial: str) -> str:
        return "com.android.adbkeyboard/.AdbIME"

    async def tap_text(self, serial: str, text: str) -> bool:
        record(serial, f"tap_text({text})")
        return get_mock(serial).tap_text(text)


_ = asyncio  # 保持导入占用（异步接口一致性）
