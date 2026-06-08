"""Small stateless HMAC-signed bearer tokens for authenticated clients."""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import time
from typing import Any


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _secret() -> bytes:
    value = os.getenv("AUTH_TOKEN_SECRET") or os.getenv("TELEGRAM_BOT_TOKEN")
    if not value:
        raise RuntimeError("AUTH_TOKEN_SECRET or TELEGRAM_BOT_TOKEN is required")
    return value.encode("utf-8")


def issue_auth_token(
    tenant_id: str,
    *,
    user: dict[str, Any],
    ttl_seconds: int = 86400,
) -> str:
    now = int(time.time())
    payload = {
        "v": 1,
        "sub": tenant_id,
        "uid": user.get("user_id"),
        "iat": now,
        "exp": now + ttl_seconds,
    }
    encoded = _b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(_secret(), encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{_b64encode(signature)}"


def verify_auth_token(token: str) -> dict[str, Any]:
    try:
        encoded, supplied_signature = token.split(".", 1)
        expected = hmac.new(
            _secret(), encoded.encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(expected, _b64decode(supplied_signature)):
            raise ValueError("invalid token signature")
        payload = json.loads(_b64decode(encoded))
    except (
        ValueError,
        TypeError,
        json.JSONDecodeError,
        binascii.Error,
        UnicodeDecodeError,
    ) as exc:
        raise ValueError("invalid auth token") from exc

    now = int(time.time())
    if payload.get("v") != 1 or not payload.get("sub"):
        raise ValueError("invalid auth token")
    if int(payload.get("exp", 0)) < now:
        raise ValueError("auth token expired")
    if int(payload.get("iat", now)) > now + 60:
        raise ValueError("auth token issued in the future")
    return payload
