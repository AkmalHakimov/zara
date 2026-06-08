"""Shared dependencies for FastAPI routes."""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Optional

from fastapi import Header, HTTPException, status
from zara.core.pipeline import get_pipeline, Pipeline

from bot.telegram_auth import validate_init_data, derive_tenant_id
from api.services.memory_protocol import (
    MemoryServiceProtocol,
    ContextServiceProtocol,
    FakeMemoryService,
    FakeContextService,
)

_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
_USE_REAL_MEMORY = os.getenv("MEMORY_BACKEND", "fake").lower() == "real"


# ── Legacy pipeline dep (kept for existing routes) ────────────────────────────

def get_pipeline_dep() -> Pipeline:
    return get_pipeline()


# ── Memory service factory ────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _build_real_memory_service() -> MemoryServiceProtocol:
    """Build and cache the real MemoryService (requires Agent 1 packages)."""
    try:
        import sqlite3
        from zara.storage.sqlite_adapter import (
            make_sqlite_connection,
            SQLiteMemoryRepository,
            SQLiteGraphRepository,
        )
        from zara.memory.services import MemoryService

        db_path = os.getenv("MEMORY_SQLITE_PATH", "./zara-memory.db")
        conn = make_sqlite_connection(db_path)
        return MemoryService(SQLiteMemoryRepository(conn), SQLiteGraphRepository(conn))
    except ImportError:
        return FakeMemoryService()


@lru_cache(maxsize=1)
def _build_real_context_service() -> ContextServiceProtocol:
    try:
        from zara.storage.sqlite_adapter import (
            make_sqlite_connection,
            SQLiteStyleRepository,
        )
        from zara.intelligence.language import LanguageStyleService
        from zara.memory.services import UserContextService

        db_path = os.getenv("MEMORY_SQLITE_PATH", "./zara-memory.db")
        conn = make_sqlite_connection(db_path)
        mem_svc = _build_real_memory_service()
        style_svc = LanguageStyleService(SQLiteStyleRepository(conn))
        return UserContextService(mem_svc, style_svc)
    except ImportError:
        return FakeContextService()


def get_memory_service() -> MemoryServiceProtocol:
    if _USE_REAL_MEMORY:
        return _build_real_memory_service()
    return FakeMemoryService()


def get_context_service() -> ContextServiceProtocol:
    if _USE_REAL_MEMORY:
        return _build_real_context_service()
    return FakeContextService()


# ── Telegram auth helpers ─────────────────────────────────────────────────────

def resolve_tenant_from_init_data(init_data: str) -> str:
    """
    Validate Telegram initData and return the internal tenant_id.

    Raises HTTP 401 if validation fails so routes never see invalid identity.
    """
    if not _BOT_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Telegram bot not configured",
        )
    try:
        user_info = validate_init_data(init_data, _BOT_TOKEN)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Telegram auth: {e}",
        ) from e
    return derive_tenant_id(user_info["user_id"])


def require_telegram_tenant(
    x_telegram_init_data: Optional[str] = Header(default=None),
) -> str:
    """
    FastAPI dependency that extracts tenant_id from the X-Telegram-InitData header.

    Raises 401 if the header is absent or the signature is invalid.
    The tenant_id is ALWAYS derived from validated Telegram identity —
    the caller never supplies it directly.
    """
    if not x_telegram_init_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-Telegram-InitData header required",
        )
    return resolve_tenant_from_init_data(x_telegram_init_data)
