"""RemoteBackend：把 DeviceBackend 接口的每一次调用转发给在线客户端执行。

用于「服务端远程控制客户端中继设备」：devices 表中 source=client 的设备
经 RoutingBackend 路由到这里，命令通过网关 WebSocket 下发到客户端，
由客户端本机的 adb 执行后回传结果。
"""

from __future__ import annotations

from phonepilot.device.adb_backend import AdbError
from phonepilot.device.base import DeviceBackend, Observation, RawDevice, UIElement

from . import registry
from .gateway import ClientGateway


def _to_error(res: dict) -> AdbError:
    err = res.get("error") or {}
    return AdbError(str(err.get("message") or "客户端命令执行失败"), str(err.get("code") or "REMOTE_ERROR"))


class RemoteBackend(DeviceBackend):
    """面向单个在线客户端的设备后端。"""

    name = "client-relay"

    def __init__(self, gateway: ClientGateway, client_uid: str):
        self.gateway = gateway
        self.client_uid = client_uid

    async def _fwd(self, action: str, args: dict | None = None) -> dict:
        res = await self.gateway.forward(self.client_uid, action, args or {})
        if not res.get("ok"):
            raise _to_error(res)
        return res.get("data") or {}

    # ---------------- 本地专用（不转发） ----------------
    async def adb_version(self) -> str:
        return str((await self._fwd("adb_version")).get("version") or "")

    async def list_devices(self) -> list[RawDevice]:
        data = await self._fwd("list_devices")
        return [
            RawDevice(serial=str(d.get("serial", "")), status=str(d.get("status", "offline")),
                      model=str(d.get("model", "")), transport=str(d.get("transport", "")))
            for d in data.get("devices", [])
        ]

    async def connect_tcp(self, host_port: str) -> str:
        return str((await self._fwd("connect_tcp", {"host_port": host_port})).get("output") or "")

    async def pair(self, host: str, port: int, code: str) -> str:
        return str((await self._fwd("pair", {"host": host, "port": port, "code": code})).get("output") or "")

    # ---------------- 观察 ----------------
    async def get_props(self, serial: str) -> dict:
        return dict((await self._fwd("get_props", {"serial": registry.real_serial(serial)})).get("props") or {})

    async def observe(self, serial: str) -> Observation:
        data = await self._fwd("observe", {"serial": registry.real_serial(serial)})
        import base64

        png = base64.b64decode(data.get("png_base64") or "")
        elements = [
            UIElement(
                text=str(e.get("text", "")), desc=str(e.get("desc", "")), rid=str(e.get("rid", "")),
                cls=str(e.get("cls", "")), pkg=str(e.get("pkg", "")),
                bounds=tuple(e.get("bounds", (0, 0, 0, 0))),  # type: ignore[arg-type]
                clickable=bool(e.get("clickable")), checkable=bool(e.get("checkable")),
                checked=bool(e.get("checked")), index=int(e.get("index", 0)),
            )
            for e in data.get("elements", [])
        ]
        return Observation(
            png=png or None,
            width=int(data.get("width") or 1080), height=int(data.get("height") or 1920),
            elements=elements,
            foreground=str(data.get("foreground") or ""),
            screen_on=bool(data.get("screen_on", True)),
            locked=bool(data.get("locked", False)),
            orientation=str(data.get("orientation") or "portrait"),
        )

    async def screenshot(self, serial: str) -> bytes:
        import base64

        data = await self._fwd("screenshot", {"serial": registry.real_serial(serial)})
        return base64.b64decode(data.get("png_base64") or "")

    async def ui_dump(self, serial: str) -> list[UIElement]:
        data = await self._fwd("ui_dump", {"serial": registry.real_serial(serial)})
        return [
            UIElement(
                text=str(e.get("text", "")), desc=str(e.get("desc", "")), rid=str(e.get("rid", "")),
                cls=str(e.get("cls", "")), pkg=str(e.get("pkg", "")),
                bounds=tuple(e.get("bounds", (0, 0, 0, 0))),  # type: ignore[arg-type]
                clickable=bool(e.get("clickable")), checkable=bool(e.get("checkable")),
                checked=bool(e.get("checked")), index=int(e.get("index", 0)),
            )
            for e in data.get("elements", [])
        ]

    # ---------------- 输入 ----------------
    async def input_tap(self, serial: str, x: int, y: int) -> None:
        await self._fwd("tap", {"serial": registry.real_serial(serial), "x": x, "y": y})

    async def input_longpress(self, serial: str, x: int, y: int, duration_ms: int = 800) -> None:
        await self._fwd("longpress", {"serial": registry.real_serial(serial), "x": x, "y": y, "duration_ms": duration_ms})

    async def input_swipe(self, serial: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        await self._fwd("swipe", {
            "serial": registry.real_serial(serial), "x1": x1, "y1": y1, "x2": x2, "y2": y2, "duration_ms": duration_ms,
        })

    async def input_text(self, serial: str, text: str, enter: bool = False) -> None:
        await self._fwd("type", {"serial": registry.real_serial(serial), "text": text, "enter": enter})

    async def input_keyevent(self, serial: str, code: str) -> None:
        await self._fwd("keyevent", {"serial": registry.real_serial(serial), "code": code})

    # ---------------- 应用 ----------------
    async def am_start_package(self, serial: str, package: str) -> str:
        return str((await self._fwd("launch", {"serial": registry.real_serial(serial), "package": package})).get("output") or "")

    async def am_start_url(self, serial: str, url: str) -> str:
        return str((await self._fwd("launch_url", {"serial": registry.real_serial(serial), "url": url})).get("output") or "")

    async def stop_app(self, serial: str, package: str) -> str:
        return str((await self._fwd("stop_app", {"serial": registry.real_serial(serial), "package": package})).get("output") or "")

    async def pm_install(self, serial: str, apk_path: str) -> str:
        """远程安装：把服务器本地 APK 变成带签名 token 的下载 URL 交给客户端。"""
        url = self.gateway.file_url(self.client_uid, apk_path)
        if not url:
            raise AdbError("REMOTE_INSTALL", "无法确定客户端可达的下载地址（请检查反向代理配置）")
        return str((await self._fwd("install", {"serial": registry.real_serial(serial), "url": url})).get("output") or "")

    async def pm_uninstall(self, serial: str, package: str) -> str:
        return str((await self._fwd("uninstall", {"serial": registry.real_serial(serial), "package": package})).get("output") or "")

    async def pm_clear(self, serial: str, package: str) -> str:
        return str((await self._fwd("clear_data", {"serial": registry.real_serial(serial), "package": package})).get("output") or "")

    async def pm_grant(self, serial: str, package: str, permission: str) -> str:
        return str(
            (await self._fwd("grant", {"serial": registry.real_serial(serial), "package": package, "permission": permission})).get("output")
            or ""
        )

    async def shell(self, serial: str, command: str) -> tuple[int, str]:
        data = await self._fwd("shell", {"serial": registry.real_serial(serial), "command": command})
        return int(data.get("exit_code", 0)), str(data.get("output") or "")

    # ---------------- 状态 ----------------
    async def foreground(self, serial: str) -> str:
        return str((await self._fwd("foreground", {"serial": registry.real_serial(serial)})).get("package") or "")

    async def is_screen_locked(self, serial: str) -> bool:
        return bool((await self._fwd("screen_locked", {"serial": registry.real_serial(serial)})).get("locked"))

    async def read_clipboard_hint(self, serial: str) -> str:
        return str((await self._fwd("ime", {"serial": registry.real_serial(serial)})).get("ime") or "")
