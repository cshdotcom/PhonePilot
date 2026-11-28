"""工作流引擎测试：步骤类型 / 变量 / 条件 / 循环 / 错误策略。"""

from __future__ import annotations

import pytest

from phonepilot.models import Run, Task
from phonepilot.workflow.engine import validate_workflow
from phonepilot.workflow.variables import VariableContext, compare_values


def _mk_task(definition, task_type="workflow") -> Task:
    return Task(id=1, name="wf", type=task_type, definition=definition, default_timeout=300, default_max_steps=15)


async def _execute(state, sessionmaker, task: Task) -> tuple:
    from phonepilot.models import Device, RunStep

    with sessionmaker() as db:
        db.add(Device(id=1, serial="MOCKA", name="mock", status="online"))
        db.commit()
        run = Run(id=1, task_id=task.id, device_id=1, status="queued")
        db.add(task)
        db.add(run)
        db.commit()
    from phonepilot.runner.worker import RunExecutor

    await RunExecutor(state, run.id).execute()
    with sessionmaker() as db:
        steps = db.query(RunStep).filter(RunStep.run_id == run.id).order_by(RunStep.index).all()
        final = db.query(Run).filter(Run.id == run.id).first()
    return final, steps


# ---------------- 定义校验 ----------------
def test_validate_workflow_ok():
    d = {
        "variables": {"pkg": "com.a"},
        "steps": [
            {"id": "a", "type": "launch", "args": {"package": "{{vars.pkg}}"}},
            {"id": "b", "type": "wait", "args": {"seconds": 0.1}},
        ],
    }
    assert validate_workflow(d) == []


def test_validate_workflow_bad_type():
    d = {"steps": [{"id": "a", "type": "不存在的步骤", "args": {}}]}
    assert len(validate_workflow(d)) == 1


def test_validate_workflow_empty():
    assert validate_workflow({}) != []
    assert validate_workflow({"steps": []}) != []


# ---------------- 变量 ----------------
def test_variables_resolution():
    class D:
        name = "Pixel"
        serial = "ABC"

    class R:
        id = 7

    ctx = VariableContext(device=D(), run=R(), base_vars={"pkg": "com.a"}, steps={"s1": {"data": {"value": "42"}}})
    assert ctx.resolve("设备 {{device.name}}({{device.serial}})") == "设备 Pixel(ABC)"
    assert ctx.resolve("run-{{run.id}}") == "run-7"
    assert ctx.resolve("{{vars.pkg}}") == "com.a"
    assert ctx.resolve("{{steps.s1.data.value}}") == "42"
    import os

    os.environ["PP_TEST_VAR"] = "hello"
    assert ctx.resolve("{{env.PP_TEST_VAR}}") == "hello"


def test_compare_values():
    assert compare_values("a", "eq", "a")
    assert compare_values("a", "ne", "b")
    assert compare_values("hello world", "contains", "world")
    assert compare_values(5, "gt", 3)
    assert compare_values(5, "lt", 3) is False


# ---------------- 执行 ----------------
@pytest.mark.asyncio
async def test_workflow_basic_run(state, sessionmaker):
    """golden：打开设置 → 等待 → 截图 → 提取文本。"""
    task = _mk_task({
        "steps": [
            {"id": "launch", "type": "launch", "args": {"package": "com.android.settings"}},
            {"id": "wait", "type": "wait", "args": {"seconds": 0.1}},
            {"id": "shot", "type": "screenshot", "args": {}},
            {"id": "assert", "type": "assert", "args": {"type": "screen_contains", "value": "Settings"}},
            {"id": "grab", "type": "extract", "args": {"pattern": "Set(tings)", "group": 1, "into": "x"}},
            {"id": "log", "type": "log", "args": {"message": "结果 {{steps.grab.data.value}}"}},
        ]
    })
    outcome, steps = await _execute(state, sessionmaker, task)
    assert outcome.status == "succeeded", outcome.error_message
    assert len(steps) == 6
    assert steps[3].action == "wf.assert"


@pytest.mark.asyncio
async def test_workflow_condition_if(state, sessionmaker):
    """golden：条件分支——出现弹窗则关闭。"""
    task = _mk_task({
        "variables": {"has_dialog": "yes"},
        "steps": [
            {"id": "check", "type": "set_var", "args": {"name": "seen", "value": "no"}},
            {
                "id": "branch", "type": "if",
                "condition": {"left": "{{vars.has_dialog}}", "op": "eq", "right": "yes"},
                "then": [
                    {"id": "close", "type": "tap", "args": {"text": "Settings"}},
                    {"id": "mark", "type": "set_var", "args": {"name": "seen", "value": "closed"}},
                ],
                "else": [
                    {"id": "skip", "type": "log", "args": {"message": "无弹窗"}},
                ],
            },
        ],
    })
    outcome, _ = await _execute(state, sessionmaker, task)
    assert outcome.status == "succeeded"
    from phonepilot.device.mock_backend import MOCK_ACTIONS

    assert any("tap" in a for a in MOCK_ACTIONS.get("MOCKA", []))


@pytest.mark.asyncio
async def test_workflow_loop_and_set_var(state, sessionmaker):
    task = _mk_task({
        "steps": [
            {"id": "init", "type": "set_var", "args": {"name": "total", "value": "0"}},
            {
                "id": "loop", "type": "loop",
                "over": ["1", "2", "3"], "as": "item", "max_iterations": 5,
                "steps": [
                    {"id": "body", "type": "log", "args": {"message": "处理 {{vars.item}}"}},
                ],
            },
        ],
    })
    outcome, steps = await _execute(state, sessionmaker, task)
    assert outcome.status == "succeeded"
    # init + loop 本身 + 3 次 body
    logs = [s for s in steps if s.action == "wf.log"]
    assert len(logs) == 3


@pytest.mark.asyncio
async def test_workflow_error_continue(state, sessionmaker):
    """断言失败但策略是 continue：整体仍成功。"""
    task = _mk_task({
        "steps": [
            {"id": "bad", "type": "assert", "args": {"type": "screen_contains", "value": "不存在的文字"},
             "on_error": {"policy": "continue"}},
            {"id": "good", "type": "log", "args": {"message": "继续执行"}},
        ]
    })
    outcome, steps = await _execute(state, sessionmaker, task)
    assert outcome.status == "succeeded"
    assert any(s.status == "error_cont" for s in steps)


@pytest.mark.asyncio
async def test_workflow_abort_on_error(state, sessionmaker):
    task = _mk_task({
        "steps": [
            {"id": "bad", "type": "assert", "args": {"type": "screen_contains", "value": "不存在的文字"}},
            {"id": "never", "type": "log", "args": {"message": "不应执行"}},
        ]
    })
    outcome, steps = await _execute(state, sessionmaker, task)
    assert outcome.status == "failed"
    assert outcome.error_code == "ASSERT_FAILED"
    assert all(s.action != "wf.log" for s in steps)


@pytest.mark.asyncio
async def test_workflow_shell_blocked_by_policy(state, sessionmaker):
    """工作流中的 shell 超出白名单 → 策略阻止。"""
    task = _mk_task({
        "steps": [
            {"id": "hack", "type": "shell", "args": {"command": "rm -rf /data"}},
        ]
    })
    outcome, _ = await _execute(state, sessionmaker, task)
    assert outcome.status == "failed"
    assert outcome.error_code == "POLICY_BLOCKED"
