"""调度器单元测试：cron / 时区 / misfire / 并发策略 / 一次性。"""

from __future__ import annotations

from datetime import datetime

import pytest

from phonepilot.models import Schedule, Task
from phonepilot.scheduler.service import apply_misfire, compute_next, schedule_due


def _sch(**kw) -> Schedule:
    defaults = dict(
        id=1, task_id=1, cron="0 8 * * *", kind="cron", timezone="Asia/Shanghai",
        enabled=True, interval_seconds=0, misfire_policy="skip", concurrency_policy="skip",
    )
    defaults.update(kw)
    return Schedule(**defaults)


def test_cron_next_run_basic():
    sch = _sch(cron="0 8 * * *")
    # 2026-11-28 00:00 UTC = 08:00 北京，下一次应是次日 08:00 北京 = 00:00 UTC
    after = datetime(2026, 11, 28, 0, 0, 0)
    nxt = compute_next(sch, after)
    assert nxt == datetime(2026, 11, 29, 0, 0, 0)


def test_cron_every_minute():
    sch = _sch(cron="* * * * *")
    after = datetime(2026, 11, 28, 12, 30, 15)
    nxt = compute_next(sch, after)
    assert nxt == datetime(2026, 11, 28, 12, 31, 0)


def test_cron_timezone_effect():
    """北京时间 09:00 的 cron 在 UTC 是 01:00。"""
    sch = _sch(cron="0 9 * * *", timezone="Asia/Shanghai")
    after = datetime(2026, 11, 28, 0, 0, 0)  # UTC 午夜 = 北京 08:00
    nxt = compute_next(sch, after)
    assert nxt == datetime(2026, 11, 28, 1, 0, 0)  # 北京 09:00 = UTC 01:00


def test_one_time_schedule():
    run_at = datetime(2026, 12, 1, 9, 0, 0)
    sch = _sch(kind="one_time", run_at=run_at, cron="")
    assert compute_next(sch, datetime(2026, 11, 28, 0, 0)) == run_at
    assert compute_next(sch, datetime(2026, 12, 2, 0, 0)) is None  # 已过期不再触发


def test_interval_schedule():
    sch = _sch(kind="interval", interval_seconds=3600, cron="")
    after = datetime(2026, 11, 28, 0, 0, 0)
    sch.last_run_at = datetime(2026, 11, 28, 0, 0, 0)
    assert compute_next(sch, after) == datetime(2026, 11, 28, 1, 0, 0)


def test_schedule_due():
    sch = _sch()
    now = datetime(2026, 11, 29, 0, 0, 0)
    sch.next_run_at = datetime(2026, 11, 29, 0, 0, 0)
    assert schedule_due(sch, now) is True
    sch.enabled = False
    assert schedule_due(sch, now) is False


def test_misfire_policies():
    now = datetime(2026, 11, 28, 12, 0, 0)
    sch = _sch()
    # 宽限期内
    sch.next_run_at = datetime(2026, 11, 28, 11, 55, 0)
    assert apply_misfire(sch, now) == (True, 1)
    # 超过宽限期：skip
    sch.next_run_at = datetime(2026, 11, 28, 10, 0, 0)
    assert apply_misfire(sch, now) == (False, 0)
    # fire_once
    sch.misfire_policy = "fire_once"
    assert apply_misfire(sch, now) == (True, 1)
    # fire_all（封顶 3）
    sch.misfire_policy = "fire_all"
    assert apply_misfire(sch, now) == (True, 3)


@pytest.mark.asyncio
async def test_scheduler_tick_fires(app, state, sessionmaker):
    """调度 tick：到期调度应创建 queued run 并前进 next_run_at。"""
    with sessionmaker() as db:
        task = Task(name="定时任务", type="workflow", definition={"steps": [
            {"id": "s1", "type": "log", "args": {"message": "hi"}}
        ]})
        db.add(task)
        db.commit()
        from datetime import timedelta

        from phonepilot.core import utcnow

        sch = Schedule(
            task_id=task.id, cron="* * * * *", timezone="Asia/Shanghai", enabled=True,
            next_run_at=utcnow() - timedelta(seconds=5),
        )
        db.add(sch)
        db.commit()
        sch_id = sch.id

    from phonepilot.scheduler.service import scheduler_tick

    result = await scheduler_tick(state)
    assert result["fired"] >= 1
    with sessionmaker() as db:
        from phonepilot.models import Run

        run = db.query(Run).filter(Run.schedule_id == sch_id).first()
        assert run is not None and run.status == "queued"
        sch = db.query(Schedule).filter(Schedule.id == sch_id).first()
        assert sch.last_run_at is not None
        assert sch.next_run_at > utcnow() - timedelta(seconds=1)
