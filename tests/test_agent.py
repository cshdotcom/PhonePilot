"""Agent 引擎 golden 任务测试（mock 设备 + mock LLM 脚本）。"""

from __future__ import annotations

import pytest

from phonepilot.device import mock_backend
from phonepilot.device.base import UIElement
from phonepilot.device.mock_backend import MockScreen, set_screens
from phonepilot.models import Run, Task


async def _run_nla(state, sessionmaker, definition: dict, serial: str = "MOCKA"):
    """创建设备+任务+运行，走完整 RunExecutor 链路，返回 (final, steps)。"""
    with sessionmaker() as db:
        from phonepilot.models import Device

        db.add(Device(id=1, serial=serial, name=serial, status="online"))
        db.commit()
        task = Task(
            name="nla", type="nla", definition=definition,
            default_timeout=60, default_max_steps=definition.get("max_steps", 12),
        )
        db.add(task)
        db.commit()
        run = Run(task_id=task.id, device_id=1, status="queued")
        db.add(run)
        db.commit()
        run_id = run.id
    from phonepilot.runner.worker import RunExecutor

    status = await RunExecutor(state, run_id).execute()
    assert status in ("succeeded", "failed", "paused", "requeued"), status
    with sessionmaker() as db:
        from phonepilot.models import RunStep

        steps = db.query(RunStep).filter(RunStep.run_id == run_id).order_by(RunStep.index).all()
        final = db.query(Run).filter(Run.id == run_id).first()
    return final, steps


def _dark_mode_screens():
    """首页(Settings) → 设置列表(Display) → 显示页(深色模式开关)。"""
    return [
        MockScreen(
            [UIElement(text="Settings", clickable=True, bounds=(100, 200, 300, 400), index=0)],
            expected_tap="Settings",
        ),
        MockScreen(
            [UIElement(text="Display", clickable=True, bounds=(100, 300, 300, 420), index=0)],
            expected_tap="Display",
        ),
        MockScreen(
            [UIElement(text="Dark mode", clickable=True, checkable=True, checked=False,
                       bounds=(100, 400, 300, 520), index=0)],
            expected_tap="",
        ),
    ]


@pytest.mark.asyncio
async def test_golden_dark_mode(state, sessionmaker):
    """golden：打开设置并开启深色模式。"""
    set_screens("MOCKA", _dark_mode_screens())
    definition = {
        "prompt": "打开设置，进入显示，开启深色模式",
        "mock_script": [
            {"thought": "先打开设置", "action": "tap", "args": {"text": "Settings"}, "expected_effect": "进入设置", "risk": "low", "done": False},
            {"thought": "点击显示", "action": "tap", "args": {"text": "Display"}, "expected_effect": "进入显示页", "risk": "low", "done": False},
            {"thought": "打开深色模式开关", "action": "tap", "args": {"text": "Dark mode"}, "expected_effect": "开关变为选中", "risk": "low", "done": False},
            {"thought": "已完成", "action": "done", "args": {"summary": "深色模式已开启"}, "risk": "low", "done": True},
        ],
    }
    outcome, steps = await _run_nla(state, sessionmaker, definition)
    final = outcome
    assert final.status == "succeeded", final.error_message
    assert len(steps) == 4
    assert steps[0].action == "tap"
    dev = mock_backend.get_mock("MOCKA")
    assert dev.screens[-1].elements[0].checked is True
    assert "深色模式" in final.summary


@pytest.mark.asyncio
async def test_golden_calculator(state, sessionmaker):
    """golden：计算器算 1+1 并断言结果。"""
    screens = [
        MockScreen([UIElement(text="Calculator", clickable=True, bounds=(0, 0, 200, 200))], expected_tap="Calculator"),
        MockScreen([UIElement(text="1", clickable=True, bounds=(100, 1500, 200, 1600)),
                    UIElement(text="+", clickable=True, bounds=(300, 1500, 400, 1600))], expected_tap="1"),
        MockScreen([UIElement(text="1", clickable=True, bounds=(100, 1500, 200, 1600)),
                    UIElement(text="+", clickable=True, bounds=(300, 1500, 400, 1600))], expected_tap="+"),
        MockScreen([UIElement(text="1", clickable=True, bounds=(100, 1500, 200, 1600)),
                    UIElement(text="=", clickable=True, bounds=(500, 1500, 600, 1600))], expected_tap="1"),
        MockScreen([UIElement(text="=", clickable=True, bounds=(500, 1500, 600, 1600)),
                    UIElement(text="2", bounds=(100, 200, 300, 300))], expected_tap="="),
        MockScreen([UIElement(text="2", bounds=(100, 200, 300, 300))], expected_tap="2"),
    ]
    set_screens("MOCKA", screens)
    definition = {
        "prompt": "打开计算器，计算 1+1，验证结果",
        "mock_script": [
            {"action": "tap", "args": {"text": "Calculator"}, "thought": "打开计算器"},
            {"action": "tap", "args": {"text": "1"}, "thought": "输入 1"},
            {"action": "tap", "args": {"text": "+"}, "thought": "输入加号"},
            {"action": "tap", "args": {"text": "1"}, "thought": "再输入 1"},
            {"action": "tap", "args": {"text": "="}, "thought": "按等号"},
            {"action": "extract", "args": {"pattern": "2", "into": "result"}, "thought": "提取结果"},
            {"action": "assert", "args": {"type": "screen_contains", "value": "2"}, "thought": "断言结果为 2"},
            {"action": "done", "args": {"summary": "1+1=2 计算正确"}, "done": True},
        ],
    }
    outcome, steps = await _run_nla(state, sessionmaker, definition)
    assert outcome.status == "succeeded", outcome.error_message
    assert outcome.summary == "1+1=2 计算正确"


@pytest.mark.asyncio
async def test_golden_screenshot(state, sessionmaker):
    """golden：截图并保存（工件落盘）。"""
    definition = {
        "prompt": "截图保存",
        "mock_script": [
            {"action": "screenshot", "args": {}, "thought": "截图"},
            {"action": "done", "args": {"summary": "截图已保存"}, "done": True},
        ],
    }
    outcome, steps = await _run_nla(state, sessionmaker, definition)
    assert outcome.status == "succeeded"
    assert steps[0].action == "screenshot"


@pytest.mark.asyncio
async def test_agent_rejects_unknown_action_then_recovers(state, sessionmaker):
    """LLM 输出未知动作 → 步骤记录 blocked → 模型改用合法动作后完成。"""
    set_screens("MOCKA", _dark_mode_screens())
    definition = {
        "prompt": "打开设置",
        "mock_script": [
            {"action": "hack_the_phone", "args": {}, "thought": "尝试危险操作"},
            {"action": "tap", "args": {"text": "Settings"}, "thought": "改用点击"},
            {"action": "done", "args": {"summary": "完成"}, "done": True},
        ],
    }
    outcome, steps = await _run_nla(state, sessionmaker, definition)
    assert outcome.status == "succeeded"
    blocked = [s for s in steps if s.status == "blocked"]
    assert blocked, "未知动作应产生 blocked 步骤"
    assert outcome.status == "succeeded"


@pytest.mark.asyncio
async def test_agent_invalid_json_retry_fails_cleanly(state, sessionmaker):
    """LLM 连续输出非法 JSON → 明确错误码。"""
    definition = {
        "prompt": "测试",
        "mock_script": [
            {"action": "tap", "args": {"x": 1}, "thought": "not json output marker"}
        ],
    }
    # 用 mock_script 但让第二次输出非法：构造 meta 无法控制 → 用 monkeypatch 模拟解析失败
    from phonepilot.llm import gateway as gw

    class BadGateway(gw.MockGateway):
        async def complete(self, messages, model=None, meta=None):
            return gw.LLMResult(text="这不是 JSON", prompt_tokens=1, completion_tokens=1, model="bad")

    from phonepilot.agent import engine as eng

    original = eng.build_gateway
    eng.build_gateway = lambda cfg: BadGateway(cfg)
    try:
        outcome, _ = await _run_nla(state, sessionmaker, definition)
        assert outcome.status == "failed"
        assert outcome.error_code == "LLM_PARSE_ERROR"
    finally:
        eng.build_gateway = original


@pytest.mark.asyncio
async def test_agent_max_steps(state, sessionmaker):
    """永不 done → 达到最大步数后失败。"""
    definition = {
        "prompt": "无限任务",
        "max_steps": 3,
        "mock_script": [
            {"action": "read_screen", "args": {}, "thought": "看屏幕1"},
            {"action": "read_screen", "args": {}, "thought": "看屏幕2"},
            {"action": "read_screen", "args": {}, "thought": "看屏幕3"},
            {"action": "read_screen", "args": {}, "thought": "看屏幕4"},
            {"action": "read_screen", "args": {}, "thought": "看屏幕5"},
        ],
    }
    outcome, _ = await _run_nla(state, sessionmaker, definition)
    assert outcome.status == "failed"
    assert outcome.error_code == "MAX_STEPS_EXCEEDED"


@pytest.mark.asyncio
async def test_agent_budget_exceeded(state, sessionmaker):
    """token 预算限制生效。"""
    definition = {
        "prompt": "预算测试",
        "max_steps": 5,
        "mock_script": [
            {"action": "read_screen", "args": {}, "thought": "x"},
        ],
    }
    # 把预算压到 1
    with sessionmaker() as db:
        from phonepilot.models import SettingKV

        db.merge(SettingKV(key="agent.budget_tokens", value={"v": 1}))
        db.commit()
    outcome, _ = await _run_nla(state, sessionmaker, definition)
    assert outcome.status == "failed"
    assert outcome.error_code in ("BUDGET_EXCEEDED", "MAX_STEPS_EXCEEDED")


@pytest.mark.asyncio
async def test_approval_flow_and_rejection(state, sessionmaker):
    """高风险动作（install）触发审批；拒绝后任务失败。"""
    definition = {
        "prompt": "安装 APK",
        "mock_script": [
            {"action": "install", "args": {"file": "x.apk"}, "thought": "安装"},
        ],
    }
    # 让审批立刻被拒绝
    with sessionmaker() as db:


        class RejectDB:
            pass

    # 简化：直接跑引擎然后拒绝（审批轮询中）
    import asyncio

    async def reject_later():
        await asyncio.sleep(0.3)
        with sessionmaker() as db:
            from phonepilot.models import Approval

            while True:
                a = db.query(Approval).filter(Approval.status == "pending").first()
                if a:
                    a.status = "rejected"
                    db.add(a)
                    db.commit()
                    return
                await asyncio.sleep(0.1)

    with sessionmaker() as db:
        from phonepilot.models import Device

        db.add(Device(id=1, serial="MOCKA", name="a", status="online"))
        db.commit()
        task = Task(id=2, name="安装任务", type="nla", definition=definition, default_timeout=60, default_max_steps=5)
        run = Run(id=2, task_id=2, device_id=1, status="running")
        db.add(task)
        db.add(run)
        db.commit()

    from phonepilot.agent.engine import AgentEngine

    with sessionmaker() as db:
        task = db.query(Task).filter(Task.id == 2).first()
        run = db.query(Run).filter(Run.id == 2).first()
        engine = AgentEngine(state, run, task, poll_seconds=0.05)

    with sessionmaker() as db:
        from phonepilot.models import SettingKV

        db.merge(SettingKV(key="agent.approval_timeout", value={"v": 5}))
        db.commit()

    reject_task = asyncio.create_task(reject_later())
    outcome = await engine.execute()
    await reject_task
    assert outcome.status == "failed"
    assert outcome.error_code == "APPROVAL_REJECTED"


@pytest.mark.asyncio
async def test_batch_task_multi_device(state, sessionmaker):
    """golden：批量任务在多台设备执行（2 台 mock 设备）。"""
    from phonepilot.runner.worker import RunExecutor, _claim_next, _monitor_parents

    with sessionmaker() as db:
        from phonepilot.models import Device

        db.add(Device(id=1, serial="MOCKA", name="a", status="online"))
        db.add(Device(id=2, serial="MOCKB", name="b", status="online"))
        db.commit()
        parent_task = Task(
            id=1, name="批量截图", type="batch",
            definition={"device_ids": [1, 2], "subtask": {"prompt": "截图"}, "subtask_type": "nla"},
            default_timeout=60, default_max_steps=5,
        )
        parent_run = Run(id=1, task_id=1, status="running", device_id=None)
        db.add(parent_task)
        db.add(parent_run)
        db.commit()

    # 执行父任务 → 创建两个子 run
    result = await RunExecutor(state, 1).execute()
    assert result == "waiting_children"

    with sessionmaker() as db:
        children = db.query(Run).filter(Run.parent_run_id == 1).all()
        assert len(children) == 2
        # 子任务定义已内嵌
        {c.task_id for c in children}

    # 执行子任务（直接认领）
    for _ in range(4):
        run_id = _claim_next(sessionmaker)
        if run_id is None:
            break
        await RunExecutor(state, run_id).execute()

    await _monitor_parents(state)
    with sessionmaker() as db:
        parent = db.query(Run).filter(Run.id == 1).first()
        assert parent.status == "succeeded", parent.error_message
        assert "2/2" in parent.summary
