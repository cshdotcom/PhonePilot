"""动作集与策略引擎单元测试。"""

from __future__ import annotations

import pytest

from phonepilot.agent.actions import ActionContext, execute_action, validate_args
from phonepilot.agent.policy import PolicyEngine
from phonepilot.core import AppError
from phonepilot.device.base import Observation, UIElement
from phonepilot.device.mock_backend import MockBackend
from phonepilot.settings_service import EffectiveSettings


# ---------------- 动作参数校验 ----------------
def test_tap_requires_target():
    with pytest.raises(AppError):
        validate_args("tap", {})
    a = validate_args("tap", {"x": 10, "y": 20})
    assert a.x == 10


def test_unknown_action_rejected():
    with pytest.raises(AppError) as e:
        validate_args("rm_rf", {})
    assert e.value.code == "UNKNOWN_ACTION"


def test_wait_bounds():
    with pytest.raises(AppError):
        validate_args("wait", {"seconds": 999})
    a = validate_args("wait", {"seconds": 1.5})
    assert a.seconds == 1.5


def test_keyevent_mapping():
    from phonepilot.device.base import map_keyevent

    assert map_keyevent("HOME") == "3"
    assert map_keyevent("KEYCODE_BACK") == "4"
    assert map_keyevent("123") == "123"
    with pytest.raises(ValueError):
        map_keyevent("not_a_key")


# ---------------- 屏幕坐标 ----------------
def test_bounds_center():
    el = UIElement(text="x", bounds=(100, 200, 300, 400))
    assert el.center() == (200, 300)


def test_find_element():
    obs = Observation(elements=[
        UIElement(text="设置", bounds=(0, 0, 100, 100)),
        UIElement(text="关于手机", desc="about", rid="com.a:id/b", bounds=(0, 100, 100, 200)),
    ])
    assert obs.find(text="设置") is not None
    assert obs.find(text="手机") is not None  # contains
    assert obs.find(rid="com.a:id/b") is not None
    assert obs.find(text="不存在的文本") is None


# ---------------- 动作执行（mock 设备） ----------------
@pytest.mark.asyncio
async def test_execute_tap_by_text():
    backend = MockBackend()
    obs = await backend.observe("MOCKA")
    ctx = ActionContext(serial="MOCKA", backend=backend, observation=obs, uploads_dir="/tmp")
    result = await execute_action("tap", {"text": "Settings"}, ctx)
    assert result.ok


@pytest.mark.asyncio
async def test_execute_tap_out_of_bounds():
    backend = MockBackend()
    obs = await backend.observe("MOCKA")
    ctx = ActionContext(serial="MOCKA", backend=backend, observation=obs, uploads_dir="/tmp")
    with pytest.raises(AppError) as e:
        await execute_action("tap", {"x": 99999, "y": 10}, ctx)
    assert e.value.code == "INVALID_ACTION_ARGS"


@pytest.mark.asyncio
async def test_assert_and_extract():
    backend = MockBackend()
    obs = await backend.observe("MOCKA")
    ctx = ActionContext(serial="MOCKA", backend=backend, observation=obs, uploads_dir="/tmp")
    r = await execute_action("assert", {"type": "screen_contains", "value": "Settings"}, ctx)
    assert r.ok
    with pytest.raises(AppError):
        await execute_action("assert", {"type": "screen_contains", "value": "不存在的"}, ctx)
    r = await execute_action("extract", {"pattern": "Set(tings)", "group": 1, "into": "x"}, ctx)
    assert r.data["value"] == "tings"


# ---------------- 策略引擎 ----------------
def _policy(**over):
    values = {
        "policy.allowed_actions": ["tap", "type", "shell", "open_url", "install"],
        "policy.shell_whitelist": ["dumpsys", "getprop"],
        "policy.allow_any_shell": False,
        "policy.url_whitelist": [],
        "policy.sensitive_keywords": ["密码", "支付"],
        "policy.risk_overrides": {},
    }
    values.update(over)
    return PolicyEngine(EffectiveSettings(values, {}))


def test_policy_blocks_unknown_action():
    p = _policy()
    a = p.assess("launch", {"package": "com.a"})  # launch 不在白名单
    assert a.level == "block"
    a2 = p.assess("install", {"file": "x.apk"})  # 在白名单但高风险 → 需审批
    assert a2.level == "approve"


def test_policy_shell_whitelist():
    p = _policy()
    assert p.assess("shell", {"command": "dumpsys battery"}).level == "allow"
    assert p.assess("shell", {"command": "rm -rf /"}).level == "block"
    p2 = _policy(**{"policy.allow_any_shell": True})
    assert p2.assess("shell", {"command": "rm -rf /"}).level == "approve"


def test_policy_sensitive_keywords_escalate():
    p = _policy()
    a = p.assess("type", {"text": "请输入支付密码"})
    assert a.risk == "high" and a.level == "approve"


def test_policy_url_whitelist():
    p = _policy(**{"policy.url_whitelist": ["example.com"]})
    assert p.assess("open_url", {"url": "https://example.com/x"}).level == "allow"
    assert p.assess("open_url", {"url": "https://evil.com/x"}).level == "block"
