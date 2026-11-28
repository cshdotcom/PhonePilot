"""出站 Webhook：HMAC 签名 + 事件订阅。"""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx

from phonepilot.core import utcnow
from phonepilot.models import Webhook


def sign_payload(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def dispatch_event(db, event: str, payload: dict) -> int:
    """向订阅了该事件的 Webhook 发送 POST（HMAC 签名头）。返回成功数。"""
    hooks = db.query(Webhook).filter(Webhook.enabled.is_(True)).all()
    sent = 0
    for hook in hooks:
        events = hook.events or []
        if events and event not in events and "*" not in events:
            continue
        body = json.dumps({"event": event, "payload": payload, "ts": utcnow().isoformat()}, ensure_ascii=False).encode()
        headers = {"Content-Type": "application/json", "X-PhonePilot-Event": event}
        if hook.secret:
            headers["X-PhonePilot-Signature"] = "sha256=" + sign_payload(hook.secret, body)
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(hook.url, content=body, headers=headers)
                hook.last_status = "ok" if resp.status_code < 400 else f"http_{resp.status_code}"
        except Exception as e:  # noqa: BLE001
            hook.last_status = f"error:{str(e)[:60]}"
        hook.last_sent_at = utcnow()
        db.add(hook)
        sent += 1
    db.commit()
    return sent


async def send_webhook(hook: Webhook, payload: dict, timeout: float = 10.0) -> tuple[bool, str]:
    """单发（管理界面测试用）。"""
    body = json.dumps(payload, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json"}
    if hook.secret:
        headers["X-PhonePilot-Signature"] = "sha256=" + sign_payload(hook.secret, body)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(hook.url, content=body, headers=headers)
            return resp.status_code < 400, f"HTTP {resp.status_code}"
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:200]
