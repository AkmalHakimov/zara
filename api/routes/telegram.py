"""
POST /api/telegram/auth — Telegram Mini App authentication endpoint.

The client sends the raw initData string from window.Telegram.WebApp.initData.
The server validates the HMAC signature and returns a session token mapping to
the authenticated internal tenant_id.

The tenant_id is NEVER accepted from the request body or query string.
It is always derived from validated Telegram identity.
"""
from __future__ import annotations

import os
import secrets
import time

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from bot.telegram_auth import validate_init_data, derive_tenant_id

router = APIRouter()

_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")

# Lightweight in-process token store.
# Production: replace with Redis / signed JWT to survive restarts.
_token_store: dict[str, dict] = {}   # token → {tenant_id, expires_at, user}
_TOKEN_TTL = 3600 * 24  # 24 hours


class TelegramAuthRequest(BaseModel):
    init_data: str


class TelegramAuthResponse(BaseModel):
    token: str
    tenant_id: str
    user: dict
    expires_in: int


@router.post("/telegram/auth", response_model=TelegramAuthResponse)
async def telegram_auth(req: TelegramAuthRequest):
    """
    Validate Telegram initData and issue a session token.

    The response tenant_id is informational only — routes use the token to
    resolve the tenant server-side and never trust a client-supplied tenant_id.
    """
    if not _BOT_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Telegram bot not configured on this server",
        )
    try:
        user_info = validate_init_data(req.init_data, _BOT_TOKEN)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
        ) from e

    tenant_id = derive_tenant_id(user_info["user_id"])
    token = secrets.token_urlsafe(32)
    expires_at = int(time.time()) + _TOKEN_TTL
    _token_store[token] = {
        "tenant_id": tenant_id,
        "expires_at": expires_at,
        "user": user_info,
    }

    return TelegramAuthResponse(
        token=token,
        tenant_id=tenant_id,
        user=user_info,
        expires_in=_TOKEN_TTL,
    )


def resolve_token(token: str) -> str:
    """Resolve a session token to a tenant_id; raise 401 if invalid/expired."""
    entry = _token_store.get(token)
    if not entry:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token",
        )
    if int(time.time()) > entry["expires_at"]:
        del _token_store[token]
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session token expired",
        )
    return entry["tenant_id"]
