"""调度器：cron / 一次性 / 固定间隔 + 时区 + misfire + 并发策略 + 工件清理。"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from croniter import croniter
from sqlalchemy.orm import Session

from phonepilot.core import utcnow
from phonepilot.models import Artifact, Run, Schedule, Task

MISFIRE_GRACE_SECONDS = 600


def compute_next(schedule: Schedule, after_utc: datetime) -> datetime | None:
    """计算下次运行时间（UTC 存储无时区时间）。"""
    tz = ZoneInfo(schedule.timezone or "Asia/Shanghai")
    after_local = after_utc.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
    if schedule.kind == "one_time":
        if schedule.run_at is None:
            return None
        target = schedule.run_at  # 已是 UTC
        return target if target > after_utc else None
    if schedule.kind == "interval":
        interval = max(60, int(schedule.interval_seconds or 60))
        base = schedule.last_run_at or after_utc
        nxt = base + timedelta(seconds=interval)
        return nxt
    # cron
    try:
        cron = schedule.cron or "* * * * *"
        it = croniter(cron, after_local)
        nxt_local = it.get_next(datetime)
        # 转回 UTC（无时区）
        nxt = nxt_local.replace(tzinfo=tz).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        return nxt
    except (ValueError, KeyError):
        return None


def schedule_due(schedule: Schedule, now: datetime | None = None) -> bool:
    now = now or utcnow()
    return bool(schedule.enabled and schedule.next_run_at and schedule.next_run_at <= now)


def apply_misfire(schedule: Schedule, now: datetime) -> tuple[bool, int]:
    """返回 (是否仍触发, 触发次数)。超过宽限期的按策略处理。"""
    if not schedule.next_run_at:
        return False, 0
    late = (now - schedule.next_run_at).total_seconds()
    if late <= MISFIRE_GRACE_SECONDS:
        return True, 1
    if schedule.misfire_policy == "fire_once":
        return True, 1
    if schedule.misfire_policy == "fire_all":
        missed = int(late // 3600) + 1  # 粗略按小时估算，最多 3 次
        return True, max(1, min(missed, 3))
    return False, 0


def create_run_for_schedule(db: Session, schedule: Schedule, now: datetime, created_by: int | None = None) -> int | None:
    """并发策略检查 + 创建 run + 前进 next_run_at。"""
    task = db.query(Task).filter(Task.id == schedule.task_id).first()
    if task is None or not task.enabled:
        return None
    active = (
        db.query(Run)
        .filter(
            Run.task_id == schedule.task_id,
            Run.status.in_(("queued", "running", "waiting_approval", "paused", "waiting_children")),
        )
        .first()
    )
    if active is not None:
        if schedule.concurrency_policy == "skip":
            schedule.last_error = f"上一轮仍在运行(run#{active.id})，本轮跳过"
            _advance(db, schedule, now)
            return None
        if schedule.concurrency_policy == "replace":
            active.status = "cancelled"
            active.error_code = "REPLACED_BY_SCHEDULE"
            active.error_message = "被新一次调度替换"
            db.add(active)
        # queue / allow → 直接再入队
    run = Run(
        task_id=schedule.task_id,
        device_id=(task.definition or {}).get("device_id"),
        status="queued",
        trigger_type="schedule",
        schedule_id=schedule.id,
        priority=task.priority,
        created_by=created_by,
    )
    db.add(run)
    _advance(db, schedule, now)
    db.commit()
    return run.id


def _advance(db: Session, schedule: Schedule, now: datetime) -> None:
    schedule.last_run_at = now
    nxt = compute_next(schedule, now)
    if schedule.kind == "one_time" or nxt is None:
        schedule.enabled = False
        schedule.next_run_at = None
    else:
        schedule.next_run_at = nxt
    db.add(schedule)


async def scheduler_loop(state) -> None:
    """常驻调度循环。"""
    while True:
        try:
            await scheduler_tick(state)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            import logging

            logging.getLogger("phonepilot.scheduler").exception("scheduler tick 失败: %s", e)
        await asyncio.sleep(float(state.env_settings.scheduler_tick_seconds))


async def scheduler_tick(state) -> dict:
    sm = state.sessionmaker
    fired = 0
    skipped = 0
    now = utcnow()
    with sm() as db:
        due = db.query(Schedule).filter(Schedule.enabled.is_(True), Schedule.next_run_at.isnot(None)).all()
        for sch in due:
            if not schedule_due(sch, now):
                continue
            trigger, times = apply_misfire(sch, now)
            if not trigger:
                skipped += 1
                sch.last_error = f"错过执行时间（{sch.next_run_at.isoformat()}），按 {sch.misfire_policy} 策略跳过"
                _advance(db, sch, now)
                db.commit()
                continue
            for _ in range(times):
                run_id = create_run_for_schedule(db, sch, now)
                if run_id:
                    fired += 1
                    state.hub.publish(run_id, {"type": "queued", "schedule_id": sch.id})
                else:
                    skipped += 1
        # one_time 且 next_run_at 为空但 run_at 未到 → 补算
        for sch in db.query(Schedule).filter(Schedule.enabled.is_(True), Schedule.next_run_at.is_(None)).all():
            if sch.kind == "one_time" and sch.run_at and sch.run_at > now:
                sch.next_run_at = sch.run_at
                db.add(sch)
        db.commit()
    await cleanup_artifacts(state)
    return {"fired": fired, "skipped": skipped}


async def cleanup_artifacts(state) -> None:
    """按保留天数清理过期工件。"""
    from phonepilot.settings_service import load_settings

    sm = state.sessionmaker
    with sm() as db:
        eff = load_settings(db, state.env_settings)
        days = int(eff.get_int("retention.artifact_days", 7))
        horizon = utcnow() - timedelta(days=days)
        expired = db.query(Artifact).filter(Artifact.created_at < horizon).all()
        for art in expired:
            try:
                if art.path and os.path.isfile(art.path):
                    os.remove(art.path)
            except OSError:
                pass
            db.delete(art)
        db.commit()
