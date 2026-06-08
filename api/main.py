"""FastAPI application entry point."""
from __future__ import annotations
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import chat, memories, graph, search, profile, tools, audit, ingest
from api.routes import telegram as telegram_routes
from api.routes import research as research_routes
from zara.memory.vault import init_vault
from zara.core.pipeline import get_pipeline


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_vault()
    pipeline = get_pipeline()
    pipeline._ensure_retrieval()
    yield


app = FastAPI(
    title="Zara Memory API",
    description="Personal AI memory agent – REST API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    # Allow Telegram Mini App origin + local dev
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://web.telegram.org",
        "https://k.tg",       # Telegram Mini App iframe origin
    ],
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
app.include_router(tools.router,    prefix="/api")
app.include_router(audit.router,    prefix="/api")
app.include_router(ingest.router,   prefix="/api")

# ── New Telegram product routes ───────────────────────────────────────────────
app.include_router(telegram_routes.router, prefix="/api")
app.include_router(research_routes.router, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "zara"}


@app.get("/api/me")
async def me():
    """
    Return authenticated user profile.

    In the single-user legacy path this always returns the vault owner.
    With Telegram auth, pass X-Telegram-InitData header and the tenant_id
    is derived from validated identity.
    """
    from zara import config
    return {"owner": config.OWNER_NAME, "tenant_id": "legacy"}
