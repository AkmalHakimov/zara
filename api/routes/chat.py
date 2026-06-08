"""Authenticated tenant-aware chat endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from api.deps import (
    get_context_service,
    get_memory_platform,
    require_telegram_tenant,
)
from api.services.memory_protocol import ContextServiceProtocol
from bot.sessions import acquire_turn, get_session_store
from zara.core.agent import run_agent

router = APIRouter()
_sessions = get_session_store()


class ChatRequest(BaseModel):
    message: str
    source: str = "telegram-mini-app"
    save: bool = True


@router.post("/chat")
async def chat(
    req: ChatRequest,
    tenant_id: str = Depends(require_telegram_tenant),
    context_svc: ContextServiceProtocol = Depends(get_context_service),
):
    async with acquire_turn(tenant_id):
        history = _sessions.get_history(tenant_id)
        context_packet = await run_in_threadpool(
            context_svc.build_context,
            tenant_id,
            req.message,
            history,
            4000,
        )
        result = await run_in_threadpool(
            run_agent,
            req.message,
            None,
            None,
            history,
            context_packet,
        )
        answer = result.get("answer") or result.get("summary") or ""
        _sessions.append_turn(tenant_id, req.message, answer)

        if req.save and not result.get("confirmation_required"):
            platform = get_memory_platform()
            await run_in_threadpool(
                platform.language_style.observe_message, tenant_id, req.message
            )
            await run_in_threadpool(
                platform.memory.learn_exchange,
                tenant_id,
                req.message,
                answer,
                req.source,
            )

        return {
            **result,
            "answer": answer,
            "sources": context_packet.get("sources", []),
            "tenant_id": tenant_id,
        }
