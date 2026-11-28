"""工作流引擎：YAML/JSON 步骤编排执行。

支持步骤：launch/stop_app/tap/type/swipe/scroll/keyevent/back/home/recents/
open_url/wait/screenshot/read_screen/assert/extract/set_var/log/ai_act/shell/
http_request/notify/human_approval/if/loop/install/uninstall/clear_data/
grant_permission/stop。
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

import httpx

from phonepilot.agent.actions import ActionContext, ActionResult, execute_action
from phonepilot.agent.engine import AgentEngine, AgentOutcome, ControlCancelled
from phonepilot.agent.policy import PolicyEngine
from phonepilot.core import AppError, utcnow
from phonepilot.models import Approval, Device, Run, RunStep, Task
from phonepilot.settings_service import EffectiveSettings, load_settings
from phonepilot.workflow.variables import VariableContext, compare_values

WORKFLOW_STEP_TYPES = {
    "launch", "stop_app", "install", "uninstall", "clear_data", "grant_permission", "revoke_permission",
    "tap", "find_and_tap", "longpress", "swipe", "scroll", "type", "keyevent", "back", "home", "recents",
    "open_url", "wait", "screenshot", "read_screen", "assert", "extract", "shell",
    "set_var", "log", "ai_act", "http_request", "notify", "human_approval", "if", "loop",
}


@dataclass
class WorkflowOutcome:
    status: str
    summary: str = ""
    error_code: str = ""
    error_message: str = ""
    steps: int = 0
    tokens: int = 0
    cost: float = 0.0


class StepError(Exception):
    def __init__(self, step: dict, message: str, code: str = "STEP_FAILED"):
        super().__init__(message)
        self.step = step
        self.code = code
        self.message = message


class WorkflowEngine:
    def __init__(self, state, run: Run, task: Task):
        self.state = state
        self.run_id = run.id
        self.task = task
        self.step_index = 0
        self.tokens = 0
        self.cost = 0.0
        with state.sessionmaker() as db:
            self.device = db.query(Device).filter(Device.id == run.device_id).first()
            if self.device is None:
                raise AppError("DEVICE_NOT_FOUND", "工作流运行缺少设备", 400)
            self.eff: EffectiveSettings = load_settings(db, state.env_settings)
            self.policy = PolicyEngine(self.eff)
        self.ctx = VariableContext(device=self.device, run=run, base_vars=(task.definition or {}).get("variables", {}))
        self.ctx.load_secrets(self.eff)

    # ---------------- 主入口 ----------------
    async def execute(self) -> WorkflowOutcome:
        definition = self.task.definition or {}
        steps = definition.get("steps", [])
        if not steps:
            return WorkflowOutcome("failed", error_code="EMPTY_WORKFLOW", error_message="工作流没有任何步骤")
        try:
            await self._run_list(steps)
            return WorkflowOutcome(
                "succeeded", summary=f"工作流完成，共 {self.step_index} 步",
                steps=self.step_index, tokens=self.tokens, cost=self.cost,
            )
        except ControlCancelled:
            return WorkflowOutcome("failed", error_code="CANCELLED", error_message="已取消",
                                   steps=self.step_index, tokens=self.tokens, cost=self.cost)
        except StepError as e:
            return WorkflowOutcome("failed", error_code=e.code, error_message=f"步骤 {e.step.get('id', '?')}: {e.message}",
                                   steps=self.step_index, tokens=self.tokens, cost=self.cost)
        except AppError as e:
            return WorkflowOutcome("failed", error_code=e.code, error_message=e.message,
                                   steps=self.step_index, tokens=self.tokens, cost=self.cost)

    async def _run_list(self, steps: list[dict]) -> None:
        for step in steps:
            await self._run_step(step)

    # ---------------- 单步 ----------------
    async def _run_step(self, step: dict, depth: int = 0) -> None:
        if depth > 8:
            raise StepError(step, "工作流嵌套过深", "NESTING_TOO_DEEP")
        await self._check_control()
        sid = str(step.get("id", f"s{self.step_index + 1}"))
        stype = str(step.get("type", ""))
        raw_args = step.get("args", {}) or {}
        on_error = step.get("on_error", {}) or {}
        t0 = time.monotonic()
        try:
            if stype == "if":
                await self._run_if(step, depth)
                result = ActionResult(message="条件分支完成")
            elif stype == "loop":
                await self._run_loop(step, depth)
                result = ActionResult(message="循环完成")
            elif stype == "set_var":
                name = self.ctx.resolve(raw_args.get("name", ""))
                value = self.ctx.resolve(raw_args.get("value"))
                self.ctx.vars[name] = value
                result = ActionResult(message=f"设置 {name}={value!r}")
            elif stype == "log":
                result = ActionResult(message=str(self.ctx.resolve(raw_args.get("message", ""))))
            elif stype == "ai_act":
                result = await self._ai_act(step)
            elif stype == "http_request":
                result = await self._http_request(step)
            elif stype == "notify":
                result = await self._notify(step)
            elif stype == "human_approval":
                result = await self._approval(step)
            else:
                args = self.ctx.resolve(raw_args)
                obs = await self.state.backend.observe(self.device.serial)
                assessment = self.policy.assess(stype, args)
                if assessment.level == "block":
                    raise StepError(step, f"策略阻止: {assessment.reason}", "POLICY_BLOCKED")
                if assessment.level == "approve":
                    outcome = await self._approval_for_action(step, args)
                    if outcome != "approved":
                        raise StepError(step, f"审批未通过({outcome})", "APPROVAL_REJECTED")
                actx = ActionContext(
                    serial=self.device.serial,
                    backend=self.state.backend,
                    observation=obs,
                    uploads_dir=self.state.env_settings.uploads_dir,
                )
                result = await asyncio.wait_for(
                    execute_action(stype if stype in ("back", "home", "recents") else stype, args, actx),
                    timeout=60,
                )
            await self._record(sid, stype, raw_args, result, t0)
            self.ctx.steps[sid] = {"ok": True, "message": result.message, "data": result.data}
        except StepError:
            raise
        except AppError as e:
            await self._handle_error(step, sid, stype, raw_args, e, t0, on_error)

    async def _handle_error(self, step, sid, stype, raw_args, err: Exception, t0, on_error: dict):
        policy = on_error.get("policy", "abort")
        retries = int(on_error.get("retries", 0) or 0)
        backoff = float(on_error.get("backoff", 1) or 1)
        message = str(err)
        code = getattr(err, "code", "STEP_FAILED")
        # 重试
        for i in range(retries):
            await asyncio.sleep(backoff * (i + 1))
            try:
                obs = await self.state.backend.observe(self.device.serial)
                actx = ActionContext(
                    serial=self.device.serial, backend=self.state.backend, observation=obs,
                    uploads_dir=self.state.env_settings.uploads_dir,
                )
                result = await execute_action(stype, self.ctx.resolve(raw_args), actx)
                await self._record(sid, stype, raw_args, result, t0, status="retry_ok")
                self.ctx.steps[sid] = {"ok": True, "message": result.message, "data": result.data}
                return
            except Exception as e2:  # noqa: BLE001
                message = str(e2)
        if policy == "continue":
            await self._record(sid, stype, raw_args, ActionResult(ok=False, message=message), t0, status="error_cont")
            self.ctx.steps[sid] = {"ok": False, "message": message}
            return
        if policy == "notify_and_pause":
            await self._set_status("paused")
            await self._record(sid, stype, raw_args, ActionResult(ok=False, message=message), t0, status="error_paused")
            raise StepError(step, message, code) from err
        raise StepError(step, message, code) from err

    # ---------------- 复合步骤 ----------------
    async def _run_if(self, step: dict, depth: int) -> None:
        cond = step.get("condition", {}) or {}
        left = self.ctx.resolve(cond.get("left", ""))
        op = cond.get("op", "eq")
        right = self.ctx.resolve(cond.get("right", ""))
        taken = compare_values(left, op, right)
        branch = step.get("then" if taken else "else", []) or []
        for sub in branch:
            await self._run_step(sub, depth + 1)

    async def _run_loop(self, step: dict, depth: int) -> None:
        items = self.ctx.resolve(step.get("over", [])) or []
        as_name = str(step.get("as", "item"))
        max_iter = int(step.get("max_iterations", 20) or 20)
        body = step.get("steps", []) or []
        if isinstance(items, list):
            for i, item in enumerate(items[:max_iter]):
                self.ctx.vars[as_name] = item
                self.ctx.vars["loop_index"] = i
                for sub in body:
                    await self._run_step(sub, depth + 1)
        elif "while_condition" in step:
            cond = step["while_condition"]
            for _ in range(max_iter):
                left = self.ctx.resolve(cond.get("left", ""))
                if not compare_values(left, cond.get("op", "eq"), self.ctx.resolve(cond.get("right", ""))):
                    break
                for sub in body:
                    await self._run_step(sub, depth + 1)

    async def _ai_act(self, step: dict) -> ActionResult:
        prompt = str(self.ctx.resolve(step.get("args", {}).get("prompt", "")))
        max_steps = int(step.get("args", {}).get("max_steps", 5) or 5)
        with self.state.sessionmaker() as db:
            run = db.query(Run).filter(Run.id == self.run_id).first()
            engine = AgentEngine(
                self.state, run, self.task, goal=prompt,
                max_steps=max_steps, start_index=self.step_index,
            )
        outcome: AgentOutcome = await engine.execute()
        self.step_index = engine.step_index
        self.tokens += outcome.tokens
        self.cost += outcome.cost
        if outcome.status != "succeeded":
            raise StepError(step, outcome.error_message or "ai_act 未完成", outcome.error_code or "AI_ACT_FAILED")
        return ActionResult(message=f"ai_act 完成: {outcome.summary}", data={"summary": outcome.summary})

    async def _http_request(self, step: dict) -> ActionResult:
        args = self.ctx.resolve(step.get("args", {})) or {}
        method = str(args.get("method", "GET")).upper()
        url = str(args.get("url", ""))
        headers = args.get("headers", {}) or {}
        body = args.get("body")
        save_as = str(args.get("save_as", ""))
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            resp = await client.request(method, url, headers=headers, json=body if isinstance(body, (dict, list)) else None,
                                        content=body if isinstance(body, str) else None)
        data = {
            "status_code": resp.status_code,
            "body": resp.text[:4000],
        }
        if save_as:
            self.ctx.vars[save_as] = data
        ok = 200 <= resp.status_code < 300
        return ActionResult(ok=ok, message=f"HTTP {resp.status_code}", data=data)

    async def _notify(self, step: dict) -> ActionResult:
        from phonepilot.integrations.webhooks import dispatch_event

        args = self.ctx.resolve(step.get("args", {})) or {}
        event = str(args.get("event", "workflow.notify"))
        payload = {"message": str(args.get("message", "")), "run_id": self.run_id}
        with self.state.sessionmaker() as db:
            await dispatch_event(db, event, payload)
        return ActionResult(message=f"已通知 {event}")

    async def _approval(self, step: dict) -> ActionResult:
        outcome = await self._approval_for_action(step, {"reason": str(self.ctx.resolve(step.get("args", {}).get("reason", "")))})
        if outcome != "approved":
            raise StepError(step, f"人工审批未通过({outcome})", "APPROVAL_REJECTED")
        return ActionResult(message="人工审批通过")

    async def _approval_for_action(self, step: dict, payload: dict) -> str:
        timeout = float(self.eff.get_int("agent.approval_timeout", 600))
        with self.state.sessionmaker() as db:
            approval = Approval(
                run_id=self.run_id, risk_type=step.get("type", "action"), payload=payload, status="pending",
            )
            db.add(approval)
            db.commit()
            approval_id = approval.id
        await self._set_status("waiting_approval")
        self.state.hub.publish(self.run_id, {"type": "approval.required", "approval_id": approval_id})
        waited = 0.0
        while waited < timeout:
            await asyncio.sleep(0.5)
            waited += 0.5
            await self._check_control()
            with self.state.sessionmaker() as db:
                row = db.query(Approval).filter(Approval.id == approval_id).first()
                st = row.status if row else "rejected"
            if st == "approved":
                await self._set_status("running")
                return "approved"
            if st == "rejected":
                await self._set_status("running")
                return "rejected"
        await self._set_status("paused")
        return "paused"

    # ---------------- 状态 ----------------
    async def _check_control(self) -> None:
        with self.state.sessionmaker() as db:
            run = db.query(Run).filter(Run.id == self.run_id).first()
            status = run.status if run else "cancelled"
        if status == "cancelled":
            raise ControlCancelled()
        while status == "paused":
            await asyncio.sleep(1.0)
            with self.state.sessionmaker() as db:
                run = db.query(Run).filter(Run.id == self.run_id).first()
                status = run.status if run else "cancelled"
            if status == "cancelled":
                raise ControlCancelled()

    async def _set_status(self, status: str) -> None:
        with self.state.sessionmaker() as db:
            db.query(Run).filter(Run.id == self.run_id).update({"status": status})
            db.commit()
        self.state.hub.publish(self.run_id, {"type": "status", "status": status})

    async def _record(self, sid: str, stype: str, args: dict, result: ActionResult, t0: float, status: str = "ok") -> None:
        self.step_index += 1
        latency = int((time.monotonic() - t0) * 1000)
        with self.state.sessionmaker() as db:
            db.add(
                RunStep(
                    run_id=self.run_id,
                    index=self.step_index,
                    observation={"step_id": sid},
                    thought=f"[{sid}] {stype}",
                    action=f"wf.{stype}",
                    action_args=self._safe_args(args),
                    action_result={"ok": result.ok, "message": result.message, "data": {k: v for k, v in result.data.items() if k != "png"}},
                    status=status,
                    latency_ms=latency,
                    model="",
                    tokens=0,
                    created_at=utcnow(),
                )
            )
            db.commit()
        self.state.hub.publish(self.run_id, {"type": "step", "index": self.step_index, "action": stype, "status": status, "message": result.message})

    def _safe_args(self, args: Any) -> dict:
        args = self.ctx.resolve(args)
        if isinstance(args, dict):
            return {k: (f"<{len(v)} bytes>" if k == "png" else v) for k, v in args.items()}
        return {"value": args}


def validate_workflow(definition: dict) -> list[str]:
    """创建/更新任务时校验工作流定义，返回错误列表。"""
    errors: list[str] = []
    if not isinstance(definition, dict):
        return ["definition 必须是对象"]
    steps = definition.get("steps", [])
    if not isinstance(steps, list) or not steps:
        return ["steps 必须是非空数组"]
    seen: set[str] = set()

    def check_step(step: dict, path: str) -> None:
        if not isinstance(step, dict):
            errors.append(f"{path}: 步骤必须是对象")
            return
        sid = str(step.get("id", ""))
        if sid and sid in seen:
            errors.append(f"{path}: 步骤 id 重复 {sid}")
        seen.add(sid)
        stype = step.get("type", "")
        if stype not in WORKFLOW_STEP_TYPES:
            errors.append(f"{path}: 未知步骤类型 {stype}")
        for branch in ("then", "else"):
            for i, sub in enumerate(step.get(branch, []) or []):
                check_step(sub, f"{path}.{branch}[{i}]")
        for i, sub in enumerate(step.get("steps", []) or [] if stype == "loop" else []):
            check_step(sub, f"{path}.loop[{i}]")

    for i, step in enumerate(steps):
        check_step(step, f"steps[{i}]")
    return errors
