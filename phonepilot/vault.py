"""静态加密保险库：云端下发配置与客户端同步数据以 AES-256-GCM 加密后入库。

主密钥优先级：
1. 环境变量 PHONEPILOT_MASTER_KEY（64 位 hex 或 base64，32 字节）；
2. {data_dir}/keys/master.key（首次启动自动生成，POSIX 下权限 0600）。

密文格式：v1.<b64(nonce)>.<b64(ciphertext+tag)>
"""

from __future__ import annotations

import base64
import json
import os
import secrets
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "v1"


def _decode_key(raw: str) -> bytes:
    raw = raw.strip()
    try:
        key = bytes.fromhex(raw)
        if len(key) == 32:
            return key
    except ValueError:
        pass
    key = base64.b64decode(raw, validate=True)
    if len(key) != 32:
        raise ValueError("PHONEPILOT_MASTER_KEY 必须是 32 字节（hex 或 base64）")
    return key


def load_or_create_master_key(data_dir: str, env_key: str | None = None) -> bytes:
    if env_key:
        return _decode_key(env_key)
    key_dir = os.path.join(data_dir, "keys")
    os.makedirs(key_dir, exist_ok=True)
    path = os.path.join(key_dir, "master.key")
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as f:
            key = bytes.fromhex(f.read().strip())
        if len(key) == 32:
            return key
    key = secrets.token_bytes(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(key.hex())
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


class Vault:
    """AES-256-GCM 加解密（进程内持有主密钥）。"""

    def __init__(self, data_dir: str, env_key: str | None = None):
        self._key = load_or_create_master_key(data_dir, env_key)
        self._aes = AESGCM(self._key)

    # ---------------- 底层 ----------------
    def _encrypt_bytes(self, plain: bytes) -> str:
        nonce = secrets.token_bytes(12)
        ct = self._aes.encrypt(nonce, plain, None)
        return f"{PREFIX}.{base64.urlsafe_b64encode(nonce).decode()}.{base64.urlsafe_b64encode(ct).decode()}"

    def _decrypt_bytes(self, token: str) -> bytes:
        try:
            ver, nonce_b64, ct_b64 = token.split(".")
            if ver != PREFIX:
                raise ValueError(f"未知密文版本: {ver}")
            nonce = base64.urlsafe_b64decode(nonce_b64)
            ct = base64.urlsafe_b64decode(ct_b64)
            return self._aes.decrypt(nonce, ct, None)
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"解密失败（主密钥是否变更？）: {e}") from e

    # ---------------- JSON 对象 ----------------
    def encrypt_json(self, obj: Any) -> str:
        return self._encrypt_bytes(json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"))

    def decrypt_json(self, token: str) -> Any:
        return json.loads(self._decrypt_bytes(token).decode("utf-8"))

    # ---------------- 单值 ----------------
    def seal_text(self, value: str) -> str:
        if not value:
            return ""
        return self._encrypt_bytes(value.encode("utf-8"))

    def open_text(self, token: str) -> str:
        if not token:
            return ""
        try:
            return self._decrypt_bytes(token).decode("utf-8")
        except ValueError:
            return ""
