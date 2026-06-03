"""FastAPI application entry point."""
from __future__ import annotations
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import chat, memories, graph, search, profile, tools, audit, ingest
from zara.memory.vault import init_vault
from zara.core.pipeline import get_pipeline


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: ensure vault exists and pipeline is primed
    init_vault()
    pipeline = get_pipeline()
    pipeline._ensure_retrieval()
    yield
    # Shutdown: nothing to clean up


app = FastAPI(
    title="Zara Memory API",
    description="Personal AI memory agent – REST API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routes
app.include_router(chat.router, prefix="/api")
app.include_router(memories.router, prefix="/api")
app.include_router(graph.router, prefix="/api")
app.include_router(search.router, prefix="/api")
app.include_router(profile.router, prefix="/api")
app.include_router(tools.router, prefix="/api")
app.include_router(audit.router, prefix="/api")
app.include_router(ingest.router, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "zara"}
