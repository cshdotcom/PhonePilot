"""设备管理 API：列表 / 刷新 / 连接 / 截图 / 安装 / 手动操作 / shell / 分组。"""

from __future__ import annotations

import os
import re

from fastapi import APIRouter, Depends, Request, UploadFile
from sqlalchemy.orm import Session

from phonepilot.agent.policy import PolicyEngine
from phonepilot.api.deps import get_current_user, get_db, get_state
from phonepilot.core import AppError, audit_log
from phonepilot.device.adb_backend import AdbError
from phonepilot.models import Device, DeviceGroup, User
from phonepilot.schemas import (
    DeviceConnectRequest,
    DevicePairRequest,
    DeviceUpdate,
    GroupCreate,
    ManualTapRequest,
    ManualTypeRequest,
    ShellRequest,
)
from phonepilot.settings_service import load_settings

router = APIRouter(prefix="/api/v1/devices", tags=["devices"])


def _device_dict(d: Device) -> dict:
    return {
        "id": d.id, "serial": d.serial, "name": d.name, "platform": d.platform,
        "model": d.model, "android_version": d.android_version,
        "connection_type": d.connection_type, "status": d.status,
        "source": d.source or "server", "client_uid": d.client_uid or "",
        "group_id": d.group_id, "tags": d.tags or [], "screen_size": d.screen_size,
        "notes": d.notes,
        "last_seen_at": d.last_seen_at.isoformat() + "Z" if d.last_seen_at else None,
        "created_at": d.created_at.isoformat() + "Z" if d.created_at else None,
    }


@router.get("")
async def list_devices(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    devices = db.query(Device).order_by(Device.id).all()
    return {"items": [_device_dict(d) for d in devices]}


@router.post("/refresh")
async def refresh_devices(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    state = get_state(request)
    stats = await state.manager.refresh(db)
    devices = db.query(Device).order_by(Device.id).all()
    audit_log(db, user.id, user.username, "devices.refresh", "device", None, stats)
    return {"stats": stats, "items": [_device_dict(d) for d in devices]}


@router.post("/connect")
async def connect_device(
    body: DeviceConnectRequest, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    state = get_state(request)
    serial = body.serial.strip()
    if re.match(r"^[0-9.]+:\d+$", serial):
        out = await state.backend.connect_tcp(serial)
        await state.manager.refresh(db)
        dev = db.query(Device).filter(Device.serial == serial).first()
        audit_log(db, user.id, user.username, "devices.connect", "device", serial, {"output": out})
        return {"ok": True, "message": out, "device": _device_dict(dev) if dev else None}
    # USB：直接登记序列号
    dev = db.query(Device).filter(Device.serial == serial).first()
    if dev is None:
        dev = Device(serial=serial, name=serial, connection_type="usb", tags=[])
        db.add(dev)
    dev.status = "online"
    db.commit()
    await state.manager.refresh(db)
    audit_log(db, user.id, user.username, "devices.connect", "device", serial)
    return {"ok": True, "message": "已登记", "device": _device_dict(dev)}


@router.post("/pair")
async def pair_device(
    body: DevicePairRequest, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    state = get_state(request)
    out = await state.backend.pair(body.host, body.port, body.code)
    audit_log(db, user.id, user.username, "devices.pair", "device", f"{body.host}:{body.port}")
    return {"ok": True, "message": out}


@router.get("/{device_id}")
async def get_device(device_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    dev = db.query(Device).filter(Device.id == device_id).first()
    if dev is None:
        raise AppError("DEVICE_NOT_FOUND", f"设备 {device_id} 不存在", 404)
    return _device_dict(dev)


@router.patch("/{device_id}")
async def update_device(
    device_id: int, body: DeviceUpdate, request: Request,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    dev = db.query(Device).filter(Device.id == device_id).first()
    if dev is None:
        raise AppError("DEVICE_NOT_FOUND", f"设备 {device_id} 不存在", 404)
    if body.name is not None:
        dev.name = body.name
    if body.group_id is not None:
        dev.group_id = body.group_id
    if body.tags is not None:
        dev.tags = body.tags
    if body.notes is not None:
        dev.notes = body.notes[:500]
    db.commit()
    audit_log(db, user.id, user.username, "devices.update", "device", device_id, body.model_dump())
    return _device_dict(dev)


@router.post("/{device_id}/screenshot")
async def device_screenshot(
    device_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    state = get_state(request)
    dev = db.query(Device).filter(Device.id == device_id).first()
    if dev is None:
        raise AppError("DEVICE_NOT_FOUND", f"设备 {device_id} 不存在", 404)
    try:
        png = await state.backend.screenshot(dev.serial)
    except AdbError as e:
        raise AppError(e.code, str(e), 502) from e
    import base64

    return {"device_id": device_id, "png_base64": base64.b64encode(png).decode(), "size": len(png)}


@router.get("/{device_id}/ui-tree")
async def device_ui_tree(
    device_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    state = get_state(request)
    dev = db.query(Device).filter(Device.id == device_id).first()
    if dev is None:
        raise AppError("DEVICE_NOT_FOUND", f"设备 {device_id} 不存在", 404)
    elements = await state.backend.ui_dump(dev.serial)
    return {
        "device_id": device_id,
        "elements": [
            {
                "index": e.index, "text": e.text, "desc": e.desc, "rid": e.rid,
                "bounds": list(e.bounds), "clickable": e.clickable,
                "checkable": e.checkable, "checked": e.checked,
            }
            for e in elements
        ],
    }


@router.post("/{device_id}/install")
async def device_install(
    device_id: int, file: UploadFile, request: Request,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    state = get_state(request)
    dev = db.query(Device).filter(Device.id == device_id).first()
    if dev is None:
        raise AppError("DEVICE_NOT_FOUND", f"设备 {device_id} 不存在", 404)
    name = os.path.basename(file.filename or "upload.apk")
    if not name.lower().endswith(".apk"):
        raise AppError("INVALID_FILE", "仅支持 .apk 文件", 400)
    os.makedirs(state.env_settings.uploads_dir, exist_ok=True)
    path = os.path.join(state.env_settings.uploads_dir, name)
    with open(path, "wb") as f:
        f.write(await file.read())
    try:
        out = await state.backend.pm_install(dev.serial, path)
    except AdbError as e:
        raise AppError(e.code, str(e), 502) from e
    audit_log(db, user.id, user.username, "devices.install", "device", device_id, {"file": name})
    return {"ok": True, "message": out, "file": name}


@router.post("/{device_id}/shell")
async def device_shell(
    device_id: int, body: ShellRequest, request: Request,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    if user.role != "admin":
        raise AppError("FORBIDDEN", "shell 仅管理员可用", 403)
    state = get_state(request)
    dev = db.query(Device).filter(Device.id == device_id).first()
    if dev is None:
        raise AppError("DEVICE_NOT_FOUND", f"设备 {device_id} 不存在", 404)
    eff = load_settings(db, state.env_settings)
    PolicyEngine(eff).assert_allowed_for_admin_shell(body.command)
    code, out = await state.backend.shell(dev.serial, body.command)
    audit_log(db, user.id, user.username, "devices.shell", "device", device_id, {"command": body.command, "code": code})
    return {"exit_code": code, "output": out[:5000]}


# ------- 人工接管手动操作 -------
@router.post("/{device_id}/tap")
async def device_manual_tap(
    device_id: int, body: ManualTapRequest, request: Request,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    state = get_state(request)
    dev = db.query(Device).filter(Device.id == device_id).first()
    if dev is None:
        raise AppError("DEVICE_NOT_FOUND", f"设备 {device_id} 不存在", 404)
    await state.backend.input_tap(dev.serial, body.x, body.y)
    audit_log(db, user.id, user.username, "devices.manual_tap", "device", device_id, {"x": body.x, "y": body.y})
    return {"ok": True}


@router.post("/{device_id}/type")
async def device_manual_type(
    device_id: int, body: ManualTypeRequest, request: Request,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    state = get_state(request)
    dev = db.query(Device).filter(Device.id == device_id).first()
    if dev is None:
        raise AppError("DEVICE_NOT_FOUND", f"设备 {device_id} 不存在", 404)
    try:
        await state.backend.input_text(dev.serial, body.text, enter=body.enter)
    except AdbError as e:
        raise AppError(e.code, str(e), 502) from e
    audit_log(db, user.id, user.username, "devices.manual_type", "device", device_id, {"length": len(body.text)})
    return {"ok": True}


@router.delete("/{device_id}")
async def delete_device(
    device_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    dev = db.query(Device).filter(Device.id == device_id).first()
    if dev is None:
        raise AppError("DEVICE_NOT_FOUND", f"设备 {device_id} 不存在", 404)
    db.delete(dev)
    db.commit()
    return {"ok": True}


# ------- 分组 -------
groups = APIRouter(prefix="/api/v1/device-groups", tags=["devices"])


@groups.get("")
async def list_groups(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    items = db.query(DeviceGroup).order_by(DeviceGroup.id).all()
    return {"items": [{"id": g.id, "name": g.name, "description": g.description} for g in items]}


@groups.post("")
async def create_group(
    body: GroupCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    g = DeviceGroup(name=body.name, description=body.description[:256])
    db.add(g)
    db.commit()
    return {"id": g.id, "name": g.name, "description": g.description}


@groups.delete("/{group_id}")
async def delete_group(group_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    g = db.query(DeviceGroup).filter(DeviceGroup.id == group_id).first()
    if g is None:
        raise AppError("NOT_FOUND", "分组不存在", 404)
    db.delete(g)
    db.commit()
    return {"ok": True}
