"""任务 CRUD + 版本 + 运行入口。"""

from __future__ import annotations

import yaml
from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.orm import Session

from phonepilot.api.deps import get_current_user, get_db, get_state
from phonepilot.core import AppError, audit_log, utcnow
from phonepilot.models import IdempotencyKey, Run, Task, TaskVersion, User
from phonepilot.schemas import RunTaskRequest, TaskCreate, TaskUpdate
from phonepilot.workflow.engine import validate_workflow

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


def _task_dict(t: Task) -> dict:
    return {
        "id": t.id, "name": t.name, "description": t.description, "type": t.type,
        "definition": t.definition or {},
        "default_timeout": t.default_timeout, "default_max_steps": t.default_max_steps,
        "priority": t.priority, "enabled": t.enabled,
        "created_at": t.created_at.isoformat() + "Z" if t.created_at else None,
        "updated_at": t.updated_at.isoformat() + "Z" if t.updated_at else None,
    }


def _validate_definition(body) -> None:
    if body.type in ("workflow", "macro") and body.definition:
        d = body.definition
        # 支持 YAML 字符串定义
        if isinstance(d, dict) and isinstance(d.get("yaml"), str):
            d = yaml.safe_load(d["yaml"])
            body.definition = d
        errors = validate_workflow(d or {})
        if errors:
            raise AppError("INVALID_WORKFLOW", "工作流定义不合法: " + "; ".join(errors), 400)
    if body.type == "nla" and body.definition is not None:
        prompt = (body.definition or {}).get("prompt", "")
        if not prompt:
            raise AppError("INVALID_TASK", "nla 任务需要在 definition.prompt 中提供自然语言指令", 400)
    if body.type == "batch" and body.definition is not None:
        d = body.definition
        if not d.get("device_ids"):
            raise AppError("INVALID_TASK", "batch 任务需要 definition.device_ids", 400)


def _ensure_writer(user: User) -> None:
    """viewer 只读：写操作一律 403。"""
    if user.role == "viewer":
        raise AppError("FORBIDDEN", "viewer 角色为只读，无法执行写操作", 403)


@router.get("")
async def list_tasks(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    items = db.query(Task).order_by(Task.id.desc()).all()
    return {"items": [_task_dict(t) for t in items]}


@router.post("", status_code=201)
async def create_task(body: TaskCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _ensure_writer(user)
    _validate_definition(body)
    task = Task(
        name=body.name, description=body.description[:512], type=body.type,
        definition=body.definition, created_by=user.id,
        default_timeout=body.default_timeout, default_max_steps=body.default_max_steps,
        priority=body.priority,
    )
    db.add(task)
    db.commit()
    db.add(TaskVersion(task_id=task.id, version=1, definition=task.definition))
    db.commit()
    audit_log(db, user.id, user.username, "task.create", "task", task.id, {"name": task.name, "type": task.type})
    return _task_dict(task)


@router.get("/{task_id}")
async def get_task(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if task is None:
        raise AppError("TASK_NOT_FOUND", f"任务 {task_id} 不存在", 404)
    return _task_dict(task)


@router.patch("/{task_id}")
async def update_task(
    task_id: int, body: TaskUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    _ensure_writer(user)
    task = db.query(Task).filter(Task.id == task_id).first()
    if task is None:
        raise AppError("TASK_NOT_FOUND", f"任务 {task_id} 不存在", 404)
    changes = body.model_dump(exclude_unset=True)
    if "definition" in changes and changes["definition"] is not None:
        merged = TaskCreate(name=task.name, type=changes.get("type", task.type), definition=changes["definition"])
        _validate_definition(merged)
        task.definition = merged.definition
        last = db.query(TaskVersion).filter(TaskVersion.task_id == task.id).order_by(TaskVersion.version.desc()).first()
        db.add(TaskVersion(task_id=task.id, version=(last.version + 1) if last else 1, definition=task.definition))
    for key in ("name", "description", "default_timeout", "default_max_steps", "priority", "enabled"):
        if key in changes and changes[key] is not None:
            setattr(task, key, changes[key])
    if "type" in changes and changes["type"]:
        task.type = changes["type"]
    task.updated_at = utcnow()
    db.commit()
    audit_log(db, user.id, user.username, "task.update", "task", task_id, changes)
    return _task_dict(task)


@router.delete("/{task_id}")
async def delete_task(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _ensure_writer(user)
    task = db.query(Task).filter(Task.id == task_id).first()
    if task is None:
        raise AppError("TASK_NOT_FOUND", f"任务 {task_id} 不存在", 404)
    db.delete(task)
    db.commit()
    audit_log(db, user.id, user.username, "task.delete", "task", task_id, {"name": task.name})
    return {"ok": True}


@router.post("/{task_id}/duplicate", status_code=201)
async def duplicate_task(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _ensure_writer(user)
    task = db.query(Task).filter(Task.id == task_id).first()
    if task is None:
        raise AppError("TASK_NOT_FOUND", f"任务 {task_id} 不存在", 404)
    copy = Task(
        name=f"{task.name} (副本)", description=task.description, type=task.type,
        definition=task.definition, created_by=user.id,
        default_timeout=task.default_timeout, default_max_steps=task.default_max_steps,
    )
    db.add(copy)
    db.commit()
    return _task_dict(copy)


@router.post("/{task_id}/run", status_code=201)
async def run_task(
    task_id: int, body: RunTaskRequest, request: Request,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if task is None:
        raise AppError("TASK_NOT_FOUND", f"任务 {task_id} 不存在", 404)
    if not task.enabled:
        raise AppError("TASK_DISABLED", "任务已禁用", 409)
    _ensure_writer(user)

    # 幂等键
    if idempotency_key:
        existing = db.query(IdempotencyKey).filter(IdempotencyKey.key == idempotency_key).first()
        if existing:
            run = db.query(Run).filter(Run.id == existing.run_id).first()
            if run:
                return {"run_id": run.id, "status": run.status, "replayed": True}

    device_id = body.device_id
    if device_id is None:
        device_id = (task.definition or {}).get("device_id")
    if task.type != "batch" and device_id is None:
        # nla/workflow 必须有设备（batch 由 definition 指定多台）
        raise AppError("NO_DEVICE", "请指定 device_id（或在任务 definition 中配置默认设备）", 400)

    input_data = dict(body.input or {})
    if body.dry_run:
        input_data["dry_run"] = True
    if task.type == "nla" and not (task.definition or {}).get("prompt") and not input_data.get("prompt"):
        raise AppError("NO_PROMPT", "nla 任务缺少 prompt", 400)

    run = Run(
        task_id=task.id, device_id=device_id if task.type != "batch" else None,
        status="queued", trigger_type="api" if body.dry_run else "manual",
        input=input_data, priority=task.priority, created_by=user.id,
        idempotency_key=idempotency_key or "",
    )
    db.add(run)
    db.commit()
    if idempotency_key:
        db.add(IdempotencyKey(key=idempotency_key, run_id=run.id))
        db.commit()
    state = get_state(request)
    state.hub.publish(run.id, {"type": "queued", "run_id": run.id})
    audit_log(db, user.id, user.username, "task.run", "run", run.id, {"task_id": task_id, "device_id": device_id})
    return {"run_id": run.id, "status": run.status, "replayed": False}


_ = yaml  # noqa
