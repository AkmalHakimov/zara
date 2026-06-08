"""
POST /api/telegram/auth — Telegram Mini App authentication endpoint.

The client sends the raw initData string from window.Telegram.WebApp.initData.
The server validates the HMAC signature and returns the authenticated internal
tenant_id. A short-lived token is also returned for future non-Telegram clients;
current Mini App API calls continue to validate initData on every request.

The tenant_id is NEVER accepted from the request body or query string.
It is always derived from validated Telegram identity.
"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from api.services.auth_tokens import issue_auth_token, verify_auth_token
from bot.telegram_auth import validate_init_data
from api.deps import resolve_telegram_tenant

router = APIRouter()

_TOKEN_TTL = 3600 * 24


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

    Product routes validate Telegram initData independently and never trust a
    client-supplied tenant_id.
    """
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if not bot_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Telegram bot not configured on this server",
        )
    try:
        user_info = validate_init_data(req.init_data, bot_token)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
        ) from e

    tenant_id = resolve_telegram_tenant(user_info)
    token = issue_auth_token(tenant_id, user=user_info, ttl_seconds=_TOKEN_TTL)

    return TelegramAuthResponse(
        token=token,
        tenant_id=tenant_id,
        user=user_info,
        expires_in=_TOKEN_TTL,
    )


def resolve_token(token: str) -> str:
    """Resolve a signed session token to a tenant_id."""
    try:
        return str(verify_auth_token(token)["sub"])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
