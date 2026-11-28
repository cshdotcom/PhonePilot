"""密码哈希 / 会话令牌 / API Key / 密钥加密。全部基于标准库 + cryptography。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta

from cryptography.fernet import Fernet

from phonepilot.core import utcnow

PBKDF_ITER = 240_000


# ---------------- 密码 ----------------
def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF_ITER)
    return f"pbkdf2_sha256${PBKDF_ITER}${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, expected = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters))
        return hmac.compare_digest(dk.hex(), expected)
    except Exception:  # noqa: BLE001
        return False


# ---------------- 会话令牌（HMAC 签名） ----------------
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def create_session_token(user_id: int, secret: str, ttl_hours: int = 72) -> str:
    payload = {"uid": user_id, "exp": (utcnow() + timedelta(hours=ttl_hours)).isoformat()}
    raw = _b64(json.dumps(payload).encode())
    sig = _b64(hmac.new(secret.encode(), raw.encode(), hashlib.sha256).digest())
    return f"{raw}.{sig}"


def parse_session_token(token: str, secret: str) -> int | None:
    try:
        raw, sig = token.split(".", 1)
        expect = _b64(hmac.new(secret.encode(), raw.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expect):
            return None
        payload = json.loads(_unb64(raw))
        if datetime.fromisoformat(payload["exp"]) < utcnow():
            return None
        return int(payload["uid"])
    except Exception:  # noqa: BLE001
        return None


# ---------------- API Key ----------------
def new_api_key() -> tuple[str, str, str]:
    """返回 (明文 key, sha256 哈希, 前缀)。"""
    raw = "ppk_" + secrets.token_urlsafe(27)
    return raw, hashlib.sha256(raw.encode()).hexdigest(), raw[:12]


def api_key_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


# ---------------- 敏感值加密（如 LLM API Key） ----------------
def _fernet(secret: str) -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
    return Fernet(key)


def encrypt_value(secret: str, value: str) -> str:
    if not value:
        return ""
    return _fernet(secret).encrypt(value.encode()).decode()


def decrypt_value(secret: str, token: str) -> str:
    if not token:
        return ""
    try:
        return _fernet(secret).decrypt(token.encode()).decode()
    except Exception:  # noqa: BLE001
        return ""


def random_secret(n: int = 32) -> str:
    return secrets.token_urlsafe(n)
