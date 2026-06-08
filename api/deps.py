"""Shared dependencies for FastAPI routes."""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Optional

from fastapi import Header, HTTPException, status
from zara.core.pipeline import get_pipeline, Pipeline
from zara.memory.factory import MemoryPlatform, create_memory_platform

from bot.telegram_auth import validate_init_data
from api.services.memory_protocol import (
    MemoryServiceProtocol,
    ContextServiceProtocol,
    FakeMemoryService,
    FakeContextService,
)
from api.services.auth_tokens import verify_auth_token

def _use_fake_memory() -> bool:
    return os.getenv("MEMORY_BACKEND", "sqlite").lower() == "fake"


# ── Legacy pipeline dep (kept for existing routes) ────────────────────────────

def get_pipeline_dep() -> Pipeline:
    return get_pipeline()


# ── Memory service factory ────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def get_memory_platform() -> MemoryPlatform:
    return create_memory_platform()


def get_memory_service() -> MemoryServiceProtocol:
    return FakeMemoryService() if _use_fake_memory() else get_memory_platform().memory


def get_context_service() -> ContextServiceProtocol:
    return FakeContextService() if _use_fake_memory() else get_memory_platform().context


def resolve_telegram_tenant(user_info: dict) -> str:
    """Resolve a validated Telegram identity to the canonical tenant id."""
    if _use_fake_memory():
        return f"tg:{user_info['user_id']}"
    display_name = " ".join(
        part for part in (user_info.get("first_name"), user_info.get("last_name")) if part
    )
    tenant = get_memory_platform().tenants.resolve_or_create(
        "telegram",
        str(user_info["user_id"]),
        display_name=display_name,
        metadata={
            "username": user_info.get("username", ""),
            "language_code": user_info.get("language_code", ""),
        },
    )
    return tenant.tenant_id


# ── Telegram auth helpers ─────────────────────────────────────────────────────

def resolve_tenant_from_init_data(init_data: str) -> str:
    """
    Validate Telegram initData and return the internal tenant_id.

    Raises HTTP 401 if validation fails so routes never see invalid identity.
    """
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if not bot_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Telegram bot not configured",
        )
    try:
        user_info = validate_init_data(init_data, bot_token)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Telegram auth: {e}",
        ) from e
    return resolve_telegram_tenant(user_info)


def require_telegram_tenant(
    x_telegram_init_data: Optional[str] = Header(
        default=None,
        alias="X-Telegram-InitData",
    ),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> str:
    """
    FastAPI dependency that extracts tenant_id from the X-Telegram-InitData header.

    Raises 401 if the header is absent or the signature is invalid.
    The tenant_id is ALWAYS derived from validated Telegram identity —
    the caller never supplies it directly.
    """
    if x_telegram_init_data:
        return resolve_tenant_from_init_data(x_telegram_init_data)

    if authorization and authorization.lower().startswith("bearer "):
        try:
            return str(verify_auth_token(authorization[7:].strip())["sub"])
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(exc),
            ) from exc

    if not x_telegram_init_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Telegram initData or bearer token required",
        )
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
