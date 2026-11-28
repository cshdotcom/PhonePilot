"""LLM 网关：OpenAI 兼容 / Anthropic / Mock，统一调用与用量统计。"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from phonepilot.core import AppError, mask_secrets


@dataclass
class LLMResult:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""
    latency_ms: int = 0
    finish_reason: str = ""


@dataclass
class LLMMessage:
    role: str  # system | user | assistant
    content: str
    image_png: bytes | None = None


def estimate_cost(costs: dict, model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """costs: {model: {"input": 每千token价格, "output": 每千token价格}}"""
    if not costs or model not in costs:
        return 0.0
    c = costs[model]
    try:
        return round(
            prompt_tokens / 1000 * float(c.get("input", 0)) + completion_tokens / 1000 * float(c.get("output", 0)),
            6,
        )
    except (TypeError, ValueError):
        return 0.0


class BaseGateway:
    provider = "base"

    def __init__(self, config: dict):
        self.cfg = config

    async def complete(self, messages: list[LLMMessage], model: str | None = None, meta: dict | None = None) -> LLMResult:
        raise NotImplementedError


class OpenAICompatibleGateway(BaseGateway):
    """OpenAI / Ollama / DeepSeek / Qwen / 任意兼容端点。"""

    provider = "openai"

    async def complete(self, messages: list[LLMMessage], model: str | None = None, meta: dict | None = None) -> LLMResult:
        model = model or self.cfg["model"]
        url = self.cfg["base_url"].rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.cfg.get("api_key"):
            headers["Authorization"] = f"Bearer {self.cfg['api_key']}"
        payload_msgs: list[dict] = []
        for m in messages:
            if m.image_png and m.role == "user":
                import base64

                b64 = base64.b64encode(m.image_png).decode()
                payload_msgs.append(
                    {
                        "role": m.role,
                        "content": [
                            {"type": "text", "text": m.content},
                            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                        ],
                    }
                )
            else:
                payload_msgs.append({"role": m.role, "content": m.content})
        body = {"model": model, "messages": payload_msgs, "max_tokens": int(self.cfg.get("max_tokens", 1024))}
        start = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self.cfg.get("timeout", 60.0)) as client:
                resp = await client.post(url, json=body, headers=headers)
                if resp.status_code != 200:
                    raise AppError(
                        "LLM_ERROR",
                        f"LLM 调用失败 HTTP {resp.status_code}: {mask_secrets(resp.text[:300])}",
                        status_code=502,
                    )
                data = resp.json()
        except httpx.HTTPError as e:
            raise AppError("LLM_ERROR", f"LLM 网络错误: {e}", 502) from e
        text = ""
        try:
            text = data["choices"][0]["message"]["content"] or ""
            finish = data["choices"][0].get("finish_reason", "")
        except (KeyError, IndexError, TypeError) as e:
            raise AppError("LLM_ERROR", f"LLM 响应格式异常: {json.dumps(data, ensure_ascii=False)[:300]}", 502) from e
        usage = data.get("usage", {}) or {}
        return LLMResult(
            text=text,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            model=model,
            latency_ms=int((time.monotonic() - start) * 1000),
            finish_reason=finish,
        )


class AnthropicGateway(BaseGateway):
    provider = "anthropic"

    async def complete(self, messages: list[LLMMessage], model: str | None = None, meta: dict | None = None) -> LLMResult:
        model = model or self.cfg["model"]
        url = self.cfg["base_url"].rstrip("/")
        if "/v1/messages" not in url:
            url = url.rstrip("/") + "/v1/messages"
        system = "\n".join(m.content for m in messages if m.role == "system")
        content: list[dict] = []
        for m in messages:
            if m.role == "system":
                continue
            if m.image_png and m.role == "user":
                import base64

                content.append(
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(m.image_png).decode()},
                    }
                )
                content.append({"type": "text", "text": m.content})
            else:
                content.append({"type": "text", "text": m.content})
        body = {"model": model, "max_tokens": int(self.cfg.get("max_tokens", 1024)), "messages": content}
        if system:
            body["system"] = system
        headers = {"Content-Type": "application/json", "anthropic-version": "2023-06-01"}
        if self.cfg.get("api_key"):
            headers["x-api-key"] = self.cfg["api_key"]
        start = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self.cfg.get("timeout", 60.0)) as client:
                resp = await client.post(url, json=body, headers=headers)
                if resp.status_code != 200:
                    raise AppError("LLM_ERROR", f"Anthropic 调用失败 HTTP {resp.status_code}: {resp.text[:300]}", 502)
                data = resp.json()
        except httpx.HTTPError as e:
            raise AppError("LLM_ERROR", f"LLM 网络错误: {e}", 502) from e
        text = "".join(b.get("text", "") for b in data.get("content", []))
        usage = data.get("usage", {}) or {}
        return LLMResult(
            text=text,
            prompt_tokens=int(usage.get("input_tokens", 0)),
            completion_tokens=int(usage.get("output_tokens", 0)),
            model=model,
            latency_ms=int((time.monotonic() - start) * 1000),
            finish_reason=data.get("stop_reason", ""),
        )


class MockGateway(BaseGateway):
    """确定性 Mock：从任务 definition.mock_script 顺序取响应；空则立即 done。"""

    provider = "mock"

    async def complete(self, messages: list[LLMMessage], model: str | None = None, meta: dict | None = None) -> LLMResult:
        meta = meta or {}
        script: list[dict] = meta.get("mock_script") or []
        idx = int(meta.get("mock_index", 0))
        if idx < len(script):
            decision = script[idx]
        else:
            decision = {"thought": "mock 完成", "action": "done", "args": {"summary": "Mock 任务完成"}, "done": True}
        text = json.dumps(decision, ensure_ascii=False)
        return LLMResult(
            text=text,
            prompt_tokens=max(1, len(str(messages)) // 8),
            completion_tokens=max(1, len(text) // 4),
            model="mock",
            latency_ms=1,
            finish_reason="stop",
        )


def build_gateway(config: dict) -> BaseGateway:
    provider = (config.get("provider") or "openai").lower()
    if provider == "anthropic":
        return AnthropicGateway(config)
    if provider == "mock":
        return MockGateway(config)
    return OpenAICompatibleGateway(config)


# ---------------- 严格 JSON 解析 ----------------
def extract_json_object(text: str) -> dict[str, Any]:
    """从 LLM 输出中提取第一个平衡的 JSON 对象（容忍 markdown 代码块）。"""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    start = text.find("{")
    if start < 0:
        raise AppError("LLM_PARSE_ERROR", f"LLM 输出中未找到 JSON 对象: {text[:120]}", 502)
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                candidate = text[start : i + 1]
                try:
                    obj = json.loads(candidate)
                    if isinstance(obj, dict):
                        return obj
                except json.JSONDecodeError:
                    break
    raise AppError("LLM_PARSE_ERROR", f"无法解析 LLM 的 JSON 输出: {text[:160]}", 502)
