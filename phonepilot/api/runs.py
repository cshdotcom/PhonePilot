"""运行 API：列表 / 详情 / 步骤 / 取消暂停恢复 / SSE 事件 / 工件 / 重跑。"""

from __future__ import annotations

import asyncio
import os

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from phonepilot.api.deps import get_current_user, get_db, get_state
from phonepilot.core import AppError, audit_log, utcnow
from phonepilot.models import Artifact, Run, RunStep, User

router = APIRouter(prefix="/api/v1/runs", tags=["runs"])


def _run_dict(r: Run) -> dict:
    task_name = r.task.name if r.task is not None else ""
    device = r.device
    return {
        "id": r.id, "task_id": r.task_id, "task_name": task_name,
        "device_id": r.device_id, "device_serial": device.serial if device else None,
        "status": r.status, "trigger_type": r.trigger_type,
        "error_code": r.error_code, "error_message": r.error_message, "summary": r.summary,
        "tokens": r.tokens, "cost": r.cost,
        "parent_run_id": r.parent_run_id, "schedule_id": r.schedule_id,
        "priority": r.priority,
        "created_at": r.created_at.isoformat() + "Z" if r.created_at else None,
        "started_at": r.started_at.isoformat() + "Z" if r.started_at else None,
        "finished_at": r.finished_at.isoformat() + "Z" if r.finished_at else None,
    }


def _step_dict(s: RunStep) -> dict:
    return {
        "id": s.id, "run_id": s.run_id, "index": s.index,
        "observation": s.observation, "thought": s.thought,
        "action": s.action, "action_args": s.action_args, "action_result": s.action_result,
        "status": s.status, "screenshot_path": s.screenshot_path,
        "latency_ms": s.latency_ms, "model": s.model, "tokens": s.tokens,
        "created_at": s.created_at.isoformat() + "Z" if s.created_at else None,
    }


@router.get("")
async def list_runs(
    status: str | None = None, task_id: int | None = None, device_id: int | None = None,
    limit: int = 20, cursor: int | None = None,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    q = db.query(Run)
    if status:
        q = q.filter(Run.status == status)
    if task_id:
        q = q.filter(Run.task_id == task_id)
    if device_id:
        q = q.filter(Run.device_id == device_id)
    if cursor:
        q = q.filter(Run.id < cursor)
    items = q.order_by(Run.id.desc()).limit(max(1, min(limit, 200))).all()
    next_cursor = items[-1].id if items and len(items) >= limit else None
    return {"items": [_run_dict(r) for r in items], "next_cursor": next_cursor}


@router.get("/{run_id}")
async def get_run(run_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    run = db.query(Run).filter(Run.id == run_id).first()
    if run is None:
        raise AppError("RUN_NOT_FOUND", f"运行 {run_id} 不存在", 404)
    return _run_dict(run)


@router.get("/{run_id}/steps")
async def run_steps(
    run_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    steps = db.query(RunStep).filter(RunStep.run_id == run_id).order_by(RunStep.index).all()
    return {"items": [_step_dict(s) for s in steps]}


@router.post("/{run_id}/cancel")
async def cancel_run(
    run_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    state = get_state(request)
    run = db.query(Run).filter(Run.id == run_id).first()
    if run is None:
        raise AppError("RUN_NOT_FOUND", f"运行 {run_id} 不存在", 404)
    if run.status in ("succeeded", "failed", "cancelled", "timeout"):
        raise AppError("ALREADY_FINISHED", "运行已结束，无法取消", 409)
    run.status = "cancelled"
    run.finished_at = run.finished_at or utcnow()
    run.error_code = run.error_code or "CANCELLED"
    db.commit()
    state.hub.publish(run_id, {"type": "status", "status": "cancelled"})
    audit_log(db, user.id, user.username, "run.cancel", "run", run_id)
    return _run_dict(run)


async def _transition(run: Run, from_status: tuple[str, ...], to_status: str, db: Session) -> Run:
    if run.status not in from_status:
        raise AppError("BAD_STATE", f"当前状态 {run.status} 不允许此操作", 409)
    run.status = to_status
    db.commit()
    return run


@router.post("/{run_id}/pause")
async def pause_run(
    run_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    state = get_state(request)
    run = db.query(Run).filter(Run.id == run_id).first()
    if run is None:
        raise AppError("RUN_NOT_FOUND", f"运行 {run_id} 不存在", 404)
    await _transition(run, ("running", "waiting_approval"), "paused", db)
    state.hub.publish(run_id, {"type": "status", "status": "paused"})
    audit_log(db, user.id, user.username, "run.pause", "run", run_id)
    return _run_dict(run)


@router.post("/{run_id}/resume")
async def resume_run(
    run_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    state = get_state(request)
    run = db.query(Run).filter(Run.id == run_id).first()
    if run is None:
        raise AppError("RUN_NOT_FOUND", f"运行 {run_id} 不存在", 404)
    await _transition(run, ("paused", "waiting_approval"), "running", db)
    state.hub.publish(run_id, {"type": "status", "status": "running"})
    audit_log(db, user.id, user.username, "run.resume", "run", run_id)
    return _run_dict(run)


@router.post("/{run_id}/retry", status_code=201)
async def retry_run(
    run_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    run = db.query(Run).filter(Run.id == run_id).first()
    if run is None:
        raise AppError("RUN_NOT_FOUND", f"运行 {run_id} 不存在", 404)
    new = Run(
        task_id=run.task_id, device_id=run.device_id, status="queued",
        trigger_type="manual", input=run.input, priority=run.priority, created_by=user.id,
        parent_run_id=run.parent_run_id,
    )
    db.add(new)
    db.commit()
    return {"run_id": new.id, "status": new.status}


@router.get("/{run_id}/events")
async def run_events(run_id: int, request: Request, db: Session = Depends(get_db)):
    """SSE 实时事件流（无需认证便于 EventSource，但仅限本机/内网部署场景）。"""
    state = get_state(request)
    run = db.query(Run).filter(Run.id == run_id).first()
    if run is None:
        raise AppError("RUN_NOT_FOUND", f"运行 {run_id} 不存在", 404)

    async def gen():
        q = await state.hub.subscribe(run_id)
        try:
            yield f"data: {__import__('json').dumps({'type': 'connected', 'run_id': run_id, 'status': run.status}, ensure_ascii=False)}\n\n"
            idle = 0.0
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=2.0)
                    import json as _json

                    yield f"data: {_json.dumps(payload, ensure_ascii=False)}\n\n"
                    idle = 0.0
                    if payload.get("type") == "status" and payload.get("status") in (
                        "succeeded", "failed", "cancelled", "timeout",
                    ):
                        yield "data: {\"type\": \"close\"}\n\n"
                        break
                except asyncio.TimeoutError:
                    idle += 2.0
                    yield ": ping\n\n"
                    if idle > 300:
                        break
        finally:
            await state.hub.unsubscribe(run_id, q)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/{run_id}/steps/{index}/screenshot")
async def step_screenshot(
    run_id: int, index: int, request: Request,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    """返回某一步的截图（路径限制在 artifacts 目录内，防穿越）。"""
    step = db.query(RunStep).filter(RunStep.run_id == run_id, RunStep.index == index).first()
    state = get_state(request)
    art_root = os.path.realpath(state.env_settings.artifacts_dir)
    path = os.path.realpath(step.screenshot_path) if step and step.screenshot_path else ""
    if not path or not os.path.isfile(path) or not path.startswith(art_root):
        raise AppError("SCREENSHOT_NOT_FOUND", f"步骤 {index} 无截图", 404)
    return FileResponse(path, media_type="image/png")


@router.get("/{run_id}/artifacts")
async def run_artifacts(run_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    arts = db.query(Artifact).filter(Artifact.run_id == run_id).order_by(Artifact.id).all()
    return {
        "items": [
            {"id": a.id, "type": a.type, "path": a.path, "size": a.size,
             "created_at": a.created_at.isoformat() + "Z" if a.created_at else None}
            for a in arts
        ]
    }


artifacts = APIRouter(prefix="/api/v1/artifacts", tags=["runs"])


@artifacts.get("/{artifact_id}/content")
async def artifact_content(artifact_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    art = db.query(Artifact).filter(Artifact.id == artifact_id).first()
    if art is None or not art.path or not os.path.isfile(art.path):
        raise AppError("ARTIFACT_NOT_FOUND", f"工件 {artifact_id} 不存在", 404)
    media = "image/png" if art.path.endswith(".png") else "application/octet-stream"
    return FileResponse(art.path, media_type=media)
