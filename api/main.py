"""FastAPI application entry point."""
from __future__ import annotations
from contextlib import asynccontextmanager
import os

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from api.routes import chat, memories, graph, search, profile, tools, audit, ingest
from api.routes import telegram as telegram_routes
from api.routes import research as research_routes
from api.deps import get_memory_platform, require_telegram_tenant
from bot.sessions import close_session_store


@asynccontextmanager
async def lifespan(app: FastAPI):
    platform = get_memory_platform()
    if os.getenv("LEGACY_API_ENABLED", "false").lower() == "true":
        from zara.memory.vault import init_vault
        from zara.core.pipeline import get_pipeline
        init_vault()
        get_pipeline()._ensure_retrieval()
    yield
    close_session_store()
    platform.close()
    get_memory_platform.cache_clear()


app = FastAPI(
    title="Zara Memory API",
    description="Personal AI memory agent – REST API",
    version="0.1.0",
    lifespan=lifespan,
)

configured_origins = [
    value.strip()
    for value in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,https://web.telegram.org,https://k.tg",
    ).split(",")
    if value.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=configured_origins,
    allow_origin_regex=r"https://.*\.telegram\.org$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Tenant-Id"],
)

# ── Existing routes ───────────────────────────────────────────────────────────
app.include_router(chat.router,     prefix="/api")
app.include_router(memories.router, prefix="/api")
app.include_router(graph.router,    prefix="/api")
app.include_router(search.router,   prefix="/api")
app.include_router(profile.router,  prefix="/api")
if os.getenv("LEGACY_API_ENABLED", "false").lower() == "true":
    app.include_router(tools.router,  prefix="/api")
    app.include_router(audit.router,  prefix="/api")
    app.include_router(ingest.router, prefix="/api")

# ── New Telegram product routes ───────────────────────────────────────────────
app.include_router(telegram_routes.router, prefix="/api")
app.include_router(research_routes.router, prefix="/api")


@app.get("/api/health")
async def health():
    try:
        get_memory_platform().ping()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="storage unavailable") from exc
    return {
        "status": "ok",
        "service": "zara",
        "storage": os.getenv("MEMORY_BACKEND", "sqlite"),
    }


@app.get("/api/me")
async def me(tenant_id: str = Depends(require_telegram_tenant)):
    """
    Return authenticated user profile.

    In the single-user legacy path this always returns the vault owner.
    With Telegram auth, pass X-Telegram-InitData header and the tenant_id
    is derived from validated identity.
    """
    return {"tenant_id": tenant_id}
