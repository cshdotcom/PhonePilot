"""RoutingBackend：按设备来源选择本地 adb 后端或客户端中继后端。

安装为 app.state.backend 后，任务引擎 / 工作流 / 手动控制对远程设备的
操作会透明地转发到对应在线客户端——即「服务端对客户端的完整控制」。
"""

from __future__ import annotations

from phonepilot.device.base import DeviceBackend, Observation, RawDevice, UIElement

from .gateway import ClientGateway
from .remote import RemoteBackend


class RoutingBackend(DeviceBackend):
    """本地 adb + 客户端中继的统一后端。"""

    name = "routing"

    def __init__(self, local: DeviceBackend, gateway: ClientGateway):
        self.local = local
        self.gateway = gateway

    def _for(self, serial: str) -> DeviceBackend:
        uid = self.gateway.device_owner(serial)
        if uid:
            return RemoteBackend(self.gateway, uid)
        return self.local

    # ---------------- 本地专用 ----------------
    async def adb_version(self) -> str:
        return await self.local.adb_version()

    async def list_devices(self) -> list[RawDevice]:
        """只列本地 adb 设备；客户端设备经网关 status 上报。"""
        return await self.local.list_devices()

    async def connect_tcp(self, host_port: str) -> str:
        return await self.local.connect_tcp(host_port)

    async def pair(self, host: str, port: int, code: str) -> str:
        return await self.local.pair(host, port, code)

    # ---------------- 按设备路由 ----------------
    async def get_props(self, serial: str) -> dict:
        return await self._for(serial).get_props(serial)

    async def observe(self, serial: str) -> Observation:
        return await self._for(serial).observe(serial)

    async def screenshot(self, serial: str) -> bytes:
        return await self._for(serial).screenshot(serial)

    async def ui_dump(self, serial: str) -> list[UIElement]:
        return await self._for(serial).ui_dump(serial)

    async def input_tap(self, serial: str, x: int, y: int) -> None:
        await self._for(serial).input_tap(serial, x, y)

    async def input_longpress(self, serial: str, x: int, y: int, duration_ms: int = 800) -> None:
        await self._for(serial).input_longpress(serial, x, y, duration_ms)

    async def input_swipe(self, serial: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        await self._for(serial).input_swipe(serial, x1, y1, x2, y2, duration_ms)

    async def input_text(self, serial: str, text: str, enter: bool = False) -> None:
        await self._for(serial).input_text(serial, text, enter)

    async def input_keyevent(self, serial: str, code: str) -> None:
        await self._for(serial).input_keyevent(serial, code)

    async def am_start_package(self, serial: str, package: str) -> str:
        return await self._for(serial).am_start_package(serial, package)

    async def am_start_url(self, serial: str, url: str) -> str:
        return await self._for(serial).am_start_url(serial, url)

    async def stop_app(self, serial: str, package: str) -> str:
        return await self._for(serial).stop_app(serial, package)

    async def pm_install(self, serial: str, apk_path: str) -> str:
        return await self._for(serial).pm_install(serial, apk_path)

    async def pm_uninstall(self, serial: str, package: str) -> str:
        return await self._for(serial).pm_uninstall(serial, package)

    async def pm_clear(self, serial: str, package: str) -> str:
        return await self._for(serial).pm_clear(serial, package)

    async def pm_grant(self, serial: str, package: str, permission: str) -> str:
        return await self._for(serial).pm_grant(serial, package, permission)

    async def shell(self, serial: str, command: str) -> tuple[int, str]:
        return await self._for(serial).shell(serial, command)

    async def foreground(self, serial: str) -> str:
        return await self._for(serial).foreground(serial)

    async def is_screen_locked(self, serial: str) -> bool:
        return await self._for(serial).is_screen_locked(serial)

    async def read_clipboard_hint(self, serial: str) -> str:
        return await self._for(serial).read_clipboard_hint(serial)
