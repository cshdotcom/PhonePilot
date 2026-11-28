"""Worker：数据库队列认领 → 按任务类型执行 → 状态流转 → Webhook 通知。"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import update

from phonepilot.core import utcnow
from phonepilot.integrations.webhooks import dispatch_event
from phonepilot.models import Device, Run, Task


class RunExecutor:
    """单次 run 的执行编排（nla / workflow / macro / batch）。"""

    def __init__(self, state, run_id: int):
        self.state = state
        self.run_id = run_id

    async def execute(self) -> str:
        sm = self.state.sessionmaker
        with sm() as db:
            run = db.query(Run).filter(Run.id == self.run_id).first()
            if run is None:
                return "missing"
            task = db.query(Task).filter(Task.id == run.task_id).first()
            if task is None:
                self._finish(db, run, "failed", error_code="TASK_NOT_FOUND", error_message="任务不存在")
                return "failed"
            if run.status == "cancelled":
                return "cancelled"
            db.query(Run).filter(Run.id == run.id).update(
                {"status": "running", "started_at": utcnow()}
            )
            db.commit()
            self.state.hub.publish(run.id, {"type": "status", "status": "running"})
            run_id, task_id = run.id, task.id
            task_type = task.type
            run_input = run.input or {}
            dry_run = bool(run_input.get("dry_run"))

            if task_type == "nla":
                from phonepilot.agent.engine import AgentEngine

                goal = (run.input or {}).get("prompt") or None
                engine = AgentEngine(self.state, run, task, goal=goal, dry_run=dry_run)
                lock = self.state.manager.lock_for(engine.serial)
                if lock.locked():
                    self._requeue(db, run_id)
                    return "requeued"
                async with lock:
                    nla_outcome = await engine.execute()
                self._finish(db, run_id, status=nla_outcome.status, summary=nla_outcome.summary,
                             error_code=nla_outcome.error_code, error_message=nla_outcome.error_message,
                             tokens=nla_outcome.tokens, cost=nla_outcome.cost)
                return nla_outcome.status

            if task_type in ("workflow", "macro"):
                from phonepilot.workflow.engine import WorkflowEngine

                lock = self.state.manager.lock_for(self._device_serial(db, run))
                if lock.locked():
                    self._requeue(db, run_id)
                    return "requeued"
                async with lock:
                    wf_outcome = await WorkflowEngine(self.state, run, task).execute()
                self._finish(db, run_id, status=wf_outcome.status, summary=wf_outcome.summary,
                             error_code=wf_outcome.error_code, error_message=wf_outcome.error_message,
                             tokens=wf_outcome.tokens, cost=wf_outcome.cost)
                return wf_outcome.status

            if task_type == "batch":
                return await self._start_batch(db, run, task)

            self._finish(db, run_id, "failed", error_code="UNKNOWN_TASK_TYPE", error_message=f"未知任务类型 {task_type}")
            return "failed"
        _ = task_id, run_input  # 保留上下文引用

    # ---------------- 批量 ----------------
    async def _start_batch(self, db, run: Run, task: Task) -> str:
        definition = task.definition or {}
        devices_ids = definition.get("device_ids", [])
        if not devices_ids:
            self._finish(db, run.id, "failed", error_code="EMPTY_BATCH", error_message="批量任务未指定 device_ids")
            return "failed"
        sub_definition = definition.get("subtask") or {"prompt": task.name}
        child_type = definition.get("subtask_type", "nla")
        for did in devices_ids:
            child = Run(
                task_id=run.task_id, device_id=did, status="queued", trigger_type="child",
                parent_run_id=run.id, priority=run.priority,
            )
            # 子任务使用 batch 内嵌定义
            child_task = self._clone_task_for_batch(db, task, sub_definition, child_type)
            child.task_id = child_task.id
            db.add(child)
        db.query(Run).filter(Run.id == run.id).update({"status": "waiting_children", "device_id": None})
        db.commit()
        self.state.hub.publish(run.id, {"type": "status", "status": "waiting_children"})
        return "waiting_children"

    def _clone_task_for_batch(self, db, task: Task, definition: dict, child_type: str) -> Task:
        t = Task(
            name=f"{task.name} [batch-child]",
            type=child_type,
            definition=definition,
            default_timeout=task.default_timeout,
            default_max_steps=task.default_max_steps,
        )
        db.add(t)
        db.commit()
        return t

    # ---------------- 工具 ----------------
    def _device_serial(self, db, run: Run) -> str:
        dev = db.query(Device).filter(Device.id == run.device_id).first()
        return dev.serial if dev else ""

    def _requeue(self, db, run_id: int) -> None:
        db.query(Run).filter(Run.id == run_id).update({"status": "queued"})
        db.commit()

    def _finish(self, db, run_id, status: str, summary: str = "", error_code: str = "",
                error_message: str = "", tokens: int = 0, cost: float = 0.0) -> None:
        # 不覆盖已取消的 run
        db.execute(
            update(Run).where(Run.id == run_id, Run.status != "cancelled").values(
                status=status, summary=summary, error_code=error_code or "",
                error_message=(error_message or "")[:1000], finished_at=utcnow(),
                tokens=tokens, cost=cost,
            )
        )
        db.commit()
        self.state.hub.publish(run_id, {"type": "status", "status": status, "summary": summary})


async def worker_loop(state) -> None:
    """常驻 worker：轮询认领 queued run。"""
    sm = state.sessionmaker
    while True:
        try:
            # 1) 批量父任务监控
            await _monitor_parents(state)
            # 2) 认领下一个 queued run
            claimed = _claim_next(sm)
            if claimed is None:
                await asyncio.sleep(float(state.env_settings.worker_poll_seconds))
                continue
            executor = RunExecutor(state, claimed)
            await executor.execute()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            import logging

            logging.getLogger("phonepilot.worker").exception("worker tick 失败: %s", e)
            await asyncio.sleep(2.0)


def _claim_next(sm) -> int | None:
    """原子认领：UPDATE ... WHERE status='queued' 按优先级/时间。"""
    with sm() as db:
        run = (
            db.query(Run)
            .filter(Run.status == "queued")
            .order_by(Run.priority.asc(), Run.id.asc())
            .first()
        )
        if run is None:
            return None
        if run.device_id is not None:
            busy = (
                db.query(Run)
                .filter(
                    Run.device_id == run.device_id,
                    Run.status.in_(("running", "waiting_approval", "paused", "waiting_children")),
                    Run.id != run.id,
                )
                .first()
            )
            if busy is not None:
                # 设备忙：跳过这一条（简单公平：轮询下一条由下个 tick 处理）
                return None
        result = db.execute(
            update(Run)
            .where(Run.id == run.id, Run.status == "queued")
            .values(status="running", worker_id=uuid.uuid4().hex[:12], started_at=utcnow())
        )
        db.commit()
        if result.rowcount:
            return run.id
        return None


async def _monitor_parents(state) -> None:
    """批量父任务：所有子 run 结束后聚合状态。"""
    sm = state.sessionmaker
    with sm() as db:
        parents = db.query(Run).filter(Run.status == "waiting_children").all()
        for parent in parents:
            children = db.query(Run).filter(Run.parent_run_id == parent.id).all()
            if not children:
                continue
            active = [c for c in children if c.status not in ("succeeded", "failed", "cancelled", "timeout")]
            if active:
                continue
            ok = sum(1 for c in children if c.status == "succeeded")
            tokens = sum(c.tokens or 0 for c in children)
            cost = round(sum(c.cost or 0.0 for c in children), 6)
            status = "succeeded" if ok == len(children) else "failed"
            message = f"批量完成：{ok}/{len(children)} 成功"
            parent.status = status
            parent.summary = message
            parent.tokens = tokens
            parent.cost = cost
            parent.finished_at = utcnow()
            parent.error_code = "" if status == "succeeded" else "BATCH_PARTIAL_FAILURE"
            parent.error_message = "" if status == "succeeded" else message
            db.add(parent)
        db.commit()
        for parent in parents:
            state.hub.publish(parent.id, {"type": "status", "status": parent.status})


async def _notify_run_finished(state) -> None:
    sm = state.sessionmaker
    with sm() as db:
        await dispatch_event(db, "run.finished", {"ts": utcnow().isoformat()})
