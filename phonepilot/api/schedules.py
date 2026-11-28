"""调度 API：CRUD + 启停 + 手动触发。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from phonepilot.api.deps import get_current_user, get_db
from phonepilot.core import AppError, audit_log, utcnow
from phonepilot.models import Run, Schedule, Task, User
from phonepilot.scheduler.service import compute_next
from phonepilot.schemas import ScheduleCreate, ScheduleUpdate

router = APIRouter(prefix="/api/v1/schedules", tags=["schedules"])


def _dict(s: Schedule, db: Session) -> dict:
    task = db.query(Task).filter(Task.id == s.task_id).first()
    return {
        "id": s.id, "name": s.name or (task.name if task else f"任务{s.task_id}"),
        "task_id": s.task_id, "task_name": task.name if task else "",
        "cron": s.cron, "run_at": s.run_at.isoformat() + "Z" if s.run_at else None,
        "kind": s.kind, "interval_seconds": s.interval_seconds, "timezone": s.timezone,
        "enabled": s.enabled,
        "next_run_at": s.next_run_at.isoformat() + "Z" if s.next_run_at else None,
        "last_run_at": s.last_run_at.isoformat() + "Z" if s.last_run_at else None,
        "misfire_policy": s.misfire_policy, "concurrency_policy": s.concurrency_policy,
        "last_error": s.last_error,
    }


@router.get("")
async def list_schedules(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    items = db.query(Schedule).order_by(Schedule.id.desc()).all()
    return {"items": [_dict(s, db) for s in items]}


@router.post("", status_code=201)
async def create_schedule(
    body: ScheduleCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    if user.role == "viewer":
        raise AppError("FORBIDDEN", "viewer 角色不能创建调度", 403)
    task = db.query(Task).filter(Task.id == body.task_id).first()
    if task is None:
        raise AppError("TASK_NOT_FOUND", f"任务 {body.task_id} 不存在", 404)
    kind = "one_time" if body.run_at is not None else ("interval" if body.interval_seconds > 0 else "cron")
    if kind == "cron":
        from croniter import croniter

        try:
            croniter(body.cron or "* * * * *")
        except (ValueError, KeyError) as e:
            raise AppError("INVALID_CRON", f"cron 表达式不合法: {e}", 400) from e
    sch = Schedule(
        name=body.name, task_id=body.task_id, cron=body.cron, run_at=body.run_at,
        kind=kind, interval_seconds=body.interval_seconds, timezone=body.timezone,
        enabled=body.enabled, misfire_policy=body.misfire_policy,
        concurrency_policy=body.concurrency_policy, created_by=user.id,
    )
    sch.next_run_at = compute_next(sch, utcnow())
    db.add(sch)
    db.commit()
    audit_log(db, user.id, user.username, "schedule.create", "schedule", sch.id, {"task_id": body.task_id})
    return _dict(sch, db)


@router.patch("/{schedule_id}")
async def update_schedule(
    schedule_id: int, body: ScheduleUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    sch = db.query(Schedule).filter(Schedule.id == schedule_id).first()
    if sch is None:
        raise AppError("NOT_FOUND", f"调度 {schedule_id} 不存在", 404)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(sch, key, value)
    if "enabled" in changes:
        if changes["enabled"]:
            sch.next_run_at = compute_next(sch, utcnow())
    else:
        sch.next_run_at = compute_next(sch, utcnow())
    db.commit()
    audit_log(db, user.id, user.username, "schedule.update", "schedule", schedule_id, changes)
    return _dict(sch, db)


@router.delete("/{schedule_id}")
async def delete_schedule(schedule_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    sch = db.query(Schedule).filter(Schedule.id == schedule_id).first()
    if sch is None:
        raise AppError("NOT_FOUND", f"调度 {schedule_id} 不存在", 404)
    db.delete(sch)
    db.commit()
    audit_log(db, user.id, user.username, "schedule.delete", "schedule", schedule_id)
    return {"ok": True}


@router.post("/{schedule_id}/trigger", status_code=201)
async def trigger_schedule(
    schedule_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    sch = db.query(Schedule).filter(Schedule.id == schedule_id).first()
    if sch is None:
        raise AppError("NOT_FOUND", f"调度 {schedule_id} 不存在", 404)
    task = db.query(Task).filter(Task.id == sch.task_id).first()
    if task is None:
        raise AppError("TASK_NOT_FOUND", "关联任务不存在", 404)
    run = Run(
        task_id=sch.task_id, device_id=(task.definition or {}).get("device_id"),
        status="queued", trigger_type="manual", schedule_id=sch.id, created_by=user.id,
    )
    db.add(run)
    sch.last_run_at = utcnow()
    db.commit()
    audit_log(db, user.id, user.username, "schedule.trigger", "run", run.id)
    return {"run_id": run.id, "status": run.status}


@router.post("/{schedule_id}/enable")
async def enable_schedule(schedule_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    sch = db.query(Schedule).filter(Schedule.id == schedule_id).first()
    if sch is None:
        raise AppError("NOT_FOUND", f"调度 {schedule_id} 不存在", 404)
    sch.enabled = True
    sch.next_run_at = compute_next(sch, utcnow())
    db.commit()
    return _dict(sch, db)


@router.post("/{schedule_id}/disable")
async def disable_schedule(schedule_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    sch = db.query(Schedule).filter(Schedule.id == schedule_id).first()
    if sch is None:
        raise AppError("NOT_FOUND", f"调度 {schedule_id} 不存在", 404)
    sch.enabled = False
    db.commit()
    return _dict(sch, db)
