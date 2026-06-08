"""Authenticated tenant-aware chat endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from api.deps import (
    get_context_service,
    get_memory_platform,
    require_telegram_tenant,
)
from api.services.memory_protocol import ContextServiceProtocol
from bot.sessions import acquire_turn, get_session_store
from zara.core.agent import execute_confirmed, run_agent

router = APIRouter()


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
    sessions = get_session_store()
    async with acquire_turn(tenant_id):
        tenant = get_memory_platform().tenants.get(tenant_id)
        history = sessions.get_history(tenant_id)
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
            tenant.display_name if tenant and tenant.display_name else "the user",
            history,
            context_packet,
            tenant_id,
        )
        answer = result.get("answer") or result.get("summary") or ""
        sessions.append_turn(tenant_id, req.message, answer)

        if result.get("confirmation_required"):
            action_id = sessions.store_pending(tenant_id, result["payload"])
            result = {
                **result,
                "requires_confirmation": True,
                "action_id": action_id,
                "action_summary": result.get("summary", ""),
                "tool_name": result.get("tool", ""),
            }
        elif req.save:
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


@router.post("/chat/confirm/{action_id}")
async def confirm_chat_action(
    action_id: str,
    tenant_id: str = Depends(require_telegram_tenant),
):
    payload = get_session_store().pop_pending(tenant_id, action_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="pending action not found or expired")
    answer = await run_in_threadpool(execute_confirmed, payload, tenant_id)
    return {"ok": True, "answer": answer}


@router.post("/chat/cancel/{action_id}")
async def cancel_chat_action(
    action_id: str,
    tenant_id: str = Depends(require_telegram_tenant),
):
    payload = get_session_store().pop_pending(tenant_id, action_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="pending action not found or expired")
    return {"ok": True}
