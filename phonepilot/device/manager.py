"""设备管理器：发现 / 注册 / 锁 / 健康检查。"""

from __future__ import annotations

import asyncio
from typing import Optional

from sqlalchemy.orm import Session

from phonepilot.core import AppError, utcnow
from phonepilot.device.adb_backend import AdbBackend, AdbError
from phonepilot.device.base import DeviceBackend
from phonepilot.device.mock_backend import MockBackend
from phonepilot.models import Device, Run


def build_backend(kind: str, adb_path: str = "adb") -> DeviceBackend:
    if kind == "mock":
        return MockBackend()
    return AdbBackend(adb_path)


class DeviceManager:
    """每设备一把 asyncio 锁，防止并发操作同一台手机。"""

    def __init__(self, backend: DeviceBackend):
        self.backend = backend
        self._locks: dict[str, asyncio.Lock] = {}

    def lock_for(self, serial: str) -> asyncio.Lock:
        if serial not in self._locks:
            self._locks[serial] = asyncio.Lock()
        return self._locks[serial]

    # ---------------- 发现 ----------------
    async def refresh(self, db: Session) -> dict:
        """从 adb devices 刷新设备表；返回统计。"""
        try:
            raw = await self.backend.list_devices()
        except AdbError as e:
            # adb 缺失：标记所有设备状态
            for d in db.query(Device).all():
                d.status = "adb_missing"
                db.add(d)
            db.commit()
            return {"total": 0, "online": 0, "error": str(e)}
        existing = {d.serial: d for d in db.query(Device).all()}
        online = 0
        for r in raw:
            dev = existing.get(r.serial)
            if dev is None:
                dev = Device(
                    serial=r.serial,
                    name=r.model or r.serial,
                    model=r.model,
                    connection_type="tcp" if ":" in r.serial else "usb",
                    tags=[],
                    capabilities={},
                )
                db.add(dev)
                existing[r.serial] = dev
            dev.status = r.status
            dev.model = r.model or dev.model
            if r.status == "online":
                online += 1
                dev.last_seen_at = utcnow()
        seen = {r.serial for r in raw}
        for serial, dev in existing.items():
            if serial not in seen:
                dev.status = "offline"
        db.commit()
        return {"total": len(raw), "online": online}

    async def ensure_online(self, db: Session, device_id: int) -> Device:
        dev = db.query(Device).filter(Device.id == device_id).first()
        if dev is None:
            raise AppError("DEVICE_NOT_FOUND", f"设备 {device_id} 不存在", 404)
        if dev.status != "online":
            raise AppError("DEVICE_OFFLINE", f"设备 {dev.serial} 当前状态为 {dev.status}，无法执行", 409)
        return dev

    def device_busy_run(self, db: Session, device_id: int, exclude_run_id: int | None = None) -> Optional[Run]:
        """该设备上是否有活跃 run（除自身外）。"""
        q = db.query(Run).filter(
            Run.device_id == device_id,
            Run.status.in_(("queued", "running", "waiting_approval", "paused")),
        )
        if exclude_run_id:
            q = q.filter(Run.id != exclude_run_id)
        return q.order_by(Run.id.desc()).first()
