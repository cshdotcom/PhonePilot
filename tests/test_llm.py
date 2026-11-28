"""LLM 输出解析与网关测试。"""

from __future__ import annotations

import pytest

from phonepilot.core import AppError
from phonepilot.llm.gateway import (
    LLMMessage,
    MockGateway,
    estimate_cost,
    extract_json_object,
)


def test_extract_plain_json():
    obj = extract_json_object('{"thought": "ok", "action": "tap", "args": {"x": 1}}')
    assert obj["action"] == "tap"


def test_extract_fenced_json():
    text = "```json\n{\"action\": \"done\", \"done\": true}\n```"
    obj = extract_json_object(text)
    assert obj["done"] is True


def test_extract_json_with_noise():
    text = '好的，我的决策是：{"thought": "x", "action": "home"} 以上。'
    obj = extract_json_object(text)
    assert obj["action"] == "home"


def test_extract_json_nested_braces():
    text = '{"args": {"text": "包含}花括号"}, "action": "type"}'
    obj = extract_json_object(text)
    assert obj["args"]["text"] == "包含}花括号"


def test_extract_invalid():
    with pytest.raises(AppError):
        extract_json_object("完全没有 JSON 的输出")


@pytest.mark.asyncio
async def test_mock_gateway_script():
    gw = MockGateway({})
    meta = {"mock_script": [{"action": "tap", "args": {"x": 1}}, {"action": "done", "done": True}], "mock_index": 0}
    r = await gw.complete([LLMMessage(role="user", content="hi")], meta=meta)
    obj = extract_json_object(r.text)
    assert obj["action"] == "tap"
    r2 = await gw.complete([LLMMessage(role="user", content="hi")], meta={**meta, "mock_index": 5})
    assert extract_json_object(r2.text)["done"] is True


def test_estimate_cost():
    costs = {"gpt-4o-mini": {"input": 0.00015, "output": 0.0006}}
    cost = estimate_cost(costs, "gpt-4o-mini", 1000, 1000)
    assert cost == pytest.approx(0.00075)
    assert estimate_cost(costs, "unknown", 100, 100) == 0.0


def test_llm_json_parse_for_agent_decision():
    """Agent Decision 模型校验。"""
    from pydantic import ValidationError

    from phonepilot.agent.engine import Decision

    d = Decision(**extract_json_object('{"thought": "t", "action": "tap", "args": {"x": 1, "y": 2}}'))
    assert d.action == "tap"
    with pytest.raises(ValidationError):
        Decision(action=123)
