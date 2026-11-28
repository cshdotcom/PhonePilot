"""ADB 命令行后端：通过 adb 二进制子进程操作真实设备（USB / TCP / 无线配对）。"""

from __future__ import annotations

import asyncio
import os
import re
import shutil

from phonepilot.core import escape_input_text, shquote
from phonepilot.device.base import (
    DeviceBackend,
    Observation,
    RawDevice,
    UIElement,
    map_keyevent,
    parse_uiautomator_xml,
)


class AdbError(Exception):
    def __init__(self, message: str, code: str = "ACTION_FAILED"):
        super().__init__(message)
        self.code = code


class AdbBackend(DeviceBackend):
    """基于 adb CLI 的实现；所有子进程走 asyncio，不阻塞事件循环。"""

    name = "adb"

    def __init__(self, adb_path: str = "adb", ui_dump_retries: int = 2):
        self.adb_path = adb_path
        self.ui_dump_retries = ui_dump_retries

    # ---------------- 基础 ----------------
    def _check_adb(self) -> None:
        if shutil.which(self.adb_path) is None and not os.path.exists(self.adb_path):
            raise AdbError("宿主机未安装 adb（platform-tools）", code="ADB_MISSING")

    async def _run(self, *args: str, timeout: float = 30.0, binary: bool = False) -> tuple[int, bytes]:
        self._check_adb()
        proc = await asyncio.create_subprocess_exec(
            self.adb_path, *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError as e:
            proc.kill()
            raise AdbError(f"adb 命令超时: {' '.join(args[:3])}...", code="TIMEOUT") from e
        return proc.returncode or 0, out

    async def _run_text(self, *args: str, timeout: float = 30.0) -> tuple[int, str]:
        code, out = await self._run(*args, timeout=timeout)
        return code, out.decode("utf-8", "replace")

    def _s(self, serial: str) -> tuple[str, str]:
        if not serial:
            raise AdbError("设备序列号为空", code="DEVICE_OFFLINE")
        return "-s", serial

    # ---------------- 发现与连接 ----------------
    async def adb_version(self) -> str:
        _, out = await self._run_text("version")
        m = re.search(r"Android Debug Bridge version ([\d.]+)", out)
        return m.group(1) if m is not None else out.strip()[:64]

    async def list_devices(self) -> list[RawDevice]:
        _, out = await self._run_text("devices", "-l")
        devices: list[RawDevice] = []
        for line in out.splitlines()[1:]:
            line = line.strip()
            if not line or line.startswith("*"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial = parts[0]
            state = parts[1]
            model = ""
            for kv in parts[2:]:
                if kv.startswith("model:"):
                    model = kv.split(":", 1)[1]
            status = {"device": "online", "unauthorized": "unauthorized"}.get(state, "offline")
            devices.append(RawDevice(serial=serial, status=status, model=model, transport=state))
        return devices

    async def connect_tcp(self, host_port: str) -> str:
        _, out = await self._run_text("connect", host_port, timeout=15)
        if "connected" not in out and "already" not in out:
            raise AdbError(f"连接失败: {out.strip()}", code="DEVICE_OFFLINE")
        return out.strip()

    async def pair(self, host: str, port: int, code: str) -> str:
        _, out = await self._run_text("pair", f"{host}:{port}", code, timeout=20)
        if "Successfully" not in out and "成功" not in out:
            raise AdbError(f"无线配对失败: {out.strip()}", code="ACTION_FAILED")
        return out.strip()

    # ---------------- 属性 ----------------
    async def get_props(self, serial: str) -> dict:
        s = self._s(serial)
        props: dict = {}
        _, ver = await self._run_text(*s, "shell", "getprop", "ro.build.version.release")
        props["android_version"] = ver.strip()
        _, model = await self._run_text(*s, "shell", "getprop", "ro.product.model")
        props["model"] = model.strip()
        _, size = await self._run_text(*s, "shell", "wm", "size")
        m = re.search(r"(\d+x\d+)", size)
        # Override size 优先（旋转/分辨率覆盖）
        om = re.search(r"Override size:\s*(\d+x\d+)", size)
        target = om if om is not None else m
        props["screen_size"] = target.group(1) if target is not None else ""
        _, density = await self._run_text(*s, "shell", "wm", "density")
        props["density"] = density.strip()
        _, battery = await self._run_text(*s, "shell", "dumpsys", "battery")
        bm = re.search(r"level:\s*(\d+)", battery)
        props["battery"] = int(bm.group(1)) if bm else -1
        props["input_method"] = await self.read_clipboard_hint(serial)
        return props

    # ---------------- 观察 ----------------
    async def screenshot(self, serial: str) -> bytes:
        s = self._s(serial)
        code, out = await self._run(*s, "exec-out", "screencap", "-p", timeout=20)
        if code != 0 or not out.startswith(b"\x89PNG"):
            raise AdbError("截图失败（设备可能离线或屏幕锁定）", code="SCREEN_LOCKED")
        return out

    async def ui_dump(self, serial: str) -> list[UIElement]:
        s = self._s(serial)
        last_err = ""
        for _ in range(self.ui_dump_retries + 1):
            _, out = await self._run_text(*s, "shell", "uiautomator", "dump", "/sdcard/phonepilot_ui.xml", timeout=20)
            if "ERROR" in out and "dump" not in out:
                last_err = out
                await asyncio.sleep(0.8)
                continue
            _, xml_text = await self._run_text(*s, "shell", "cat", "/sdcard/phonepilot_ui.xml", timeout=10)
            elements = parse_uiautomator_xml(xml_text)
            if elements:
                return elements
            last_err = xml_text[:200]
            await asyncio.sleep(0.8)
        raise AdbError(f"UI 树获取失败: {last_err[:120]}", code="ACTION_FAILED")

    async def observe(self, serial: str) -> Observation:
        png, elements = await asyncio.gather(self.screenshot(serial), self.ui_dump(serial))
        props = await self.get_props(serial)
        size = props.get("screen_size", "1080x1920")
        try:
            w, h = (int(x) for x in size.split("x"))
        except ValueError:
            w, h = 1080, 1920
        return Observation(
            png=png,
            width=w,
            height=h,
            elements=elements,
            foreground=await self.foreground(serial),
            screen_on=not await self.is_screen_off(serial),
            locked=await self.is_screen_locked(serial),
            orientation="landscape" if w > h else "portrait",
        )

    async def is_screen_locked(self, serial: str) -> bool:
        s = self._s(serial)
        _, out = await self._run_text(*s, "shell", "dumpsys", "window")
        # 无锁屏策略且非 KeyguardShowing 视为未锁
        if "mDreamingLockscreen=false" in out and "KeyguardShowing=false" in out.replace(" ", ""):
            return False
        if re.search(r"mKeyguardShowing=true|KeyguardShowing=true|mShowingDream=true", out):
            return True
        _, out2 = await self._run_text(*s, "shell", "dumpsys", "power")
        return bool(re.search(r"mHoldingDisplaySuspendBlocker=false|Display Power: state=OFF", out2))

    async def is_screen_off(self, serial: str) -> bool:
        s = self._s(serial)
        _, out = await self._run_text(*s, "shell", "dumpsys", "power")
        return "Display Power: state=ON" not in out

    async def foreground(self, serial: str) -> str:
        s = self._s(serial)
        _, out = await self._run_text(*s, "shell", "dumpsys", "activity", "activities")
        m = re.search(r"topResumedActivity=.*?(\w+(?:\.\w+){2,})/\S+", out)
        if not m:
            m = re.search(r"ResumedActivity:.*?(\w+(?:\.\w+){2,})/", out)
        if not m:
            _, wout = await self._run_text(*s, "shell", "dumpsys", "window")
            m = re.search(r"mCurrentFocus=.*?(\w+(?:\.\w+){2,})", wout)
        return m.group(1) if m else ""

    # ---------------- 输入 ----------------
    async def input_tap(self, serial: str, x: int, y: int) -> None:
        s = self._s(serial)
        code, out = await self._run_text(*s, "shell", "input", "tap", str(x), str(y))
        self._raise_if_error(code, out)

    async def input_longpress(self, serial: str, x: int, y: int, duration_ms: int = 800) -> None:
        s = self._s(serial)
        code, out = await self._run_text(
            *s, "shell", "input", "swipe", str(x), str(y), str(x), str(y), str(duration_ms)
        )
        self._raise_if_error(code, out)

    async def input_swipe(self, serial: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        s = self._s(serial)
        code, out = await self._run_text(
            *s, "shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms)
        )
        self._raise_if_error(code, out)

    async def input_text(self, serial: str, text: str, enter: bool = False) -> None:
        s = self._s(serial)
        if not text:
            return
        # 中文/非 ASCII 需要 ADB Keyboard 广播
        if any(ord(c) > 127 for c in text):
            ime = await self.read_clipboard_hint(serial)
            if "adbkeyboard" not in ime.lower():
                raise AdbError(
                    "中文输入需要安装 ADB Keyboard(com.android.adbkeyboard) 并设为默认输入法",
                    code="ACTION_FAILED",
                )
            code, out = await self._run_text(
                *s, "shell", "am", "broadcast", "-a", "ADB_INPUT_TEXT", "--es", "msg", shquote(text)
            )
            self._raise_if_error(code, out)
        else:
            code, out = await self._run_text(*s, "shell", "input", "text", escape_input_text(text))
            self._raise_if_error(code, out)
        if enter:
            await self.input_keyevent(serial, "ENTER")

    async def input_keyevent(self, serial: str, code_: str) -> None:
        s = self._s(serial)
        code, out = await self._run_text(*s, "shell", "input", "keyevent", map_keyevent(code_))
        self._raise_if_error(code, out)

    # ---------------- 应用 ----------------
    async def am_start_package(self, serial: str, package: str) -> str:
        s = self._s(serial)
        _, out = await self._run_text(
            *s, "shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1"
        )
        if "No activities found" in out or "aborted" in out.lower():
            raise AdbError(f"无法启动应用 {package}（未安装或无启动入口）", code="ACTION_FAILED")
        return out.strip()[:200]

    async def am_start_url(self, serial: str, url: str) -> str:
        s = self._s(serial)
        _, out = await self._run_text(
            *s, "shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", shquote(url)
        )
        if "Error" in out or "Activity does not exist" in out:
            raise AdbError(f"打开 URL 失败: {out.strip()[:120]}", code="ACTION_FAILED")
        return out.strip()[:200]

    async def stop_app(self, serial: str, package: str) -> str:
        s = self._s(serial)
        _, out = await self._run_text(*s, "shell", "am", "force-stop", package)
        return out.strip()

    async def pm_install(self, serial: str, apk_path: str) -> str:
        s = self._s(serial)
        _, out = await self._run_text(*s, "install", "-r", apk_path, timeout=180)
        if "Success" not in out:
            raise AdbError(f"APK 安装失败: {out.strip()[:200]}", code="ACTION_FAILED")
        return out.strip()

    async def pm_uninstall(self, serial: str, package: str) -> str:
        s = self._s(serial)
        _, out = await self._run_text(*s, "shell", "pm", "uninstall", package)
        if "Success" not in out and "Failure" in out:
            raise AdbError(f"卸载失败: {out.strip()[:120]}", code="ACTION_FAILED")
        return out.strip()

    async def pm_clear(self, serial: str, package: str) -> str:
        s = self._s(serial)
        _, out = await self._run_text(*s, "shell", "pm", "clear", package)
        if "Success" not in out:
            raise AdbError(f"清除数据失败: {out.strip()[:120]}", code="ACTION_FAILED")
        return out.strip()

    async def pm_grant(self, serial: str, package: str, permission: str) -> str:
        s = self._s(serial)
        _, out = await self._run_text(*s, "shell", "pm", "grant", package, permission)
        if "Exception" in out or "Error" in out:
            raise AdbError(f"授权失败: {out.strip()[:120]}", code="ACTION_FAILED")
        return out.strip()

    async def shell(self, serial: str, command: str) -> tuple[int, str]:
        s = self._s(serial)
        return await self._run_text(*s, "shell", command, timeout=30)

    async def read_clipboard_hint(self, serial: str) -> str:
        s = self._s(serial)
        try:
            _, out = await self._run_text(*s, "shell", "settings", "get", "secure", "default_input_method")
            return out.strip()
        except AdbError:
            return ""

    def _raise_if_error(self, code: int, out: str) -> None:
        if code != 0:
            raise AdbError(f"命令失败: {out.strip()[:160]}", code="ACTION_FAILED")
