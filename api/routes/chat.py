"""POST /api/chat — optimized: answer first, learn in background."""
from __future__ import annotations
import logging
import time
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from api.deps import get_pipeline_dep
from zara.core.pipeline import Pipeline

log = logging.getLogger(__name__)
router = APIRouter()


class ChatRequest(BaseModel):
    message: str
    source: str = "web"
    review: bool = False   # True → memories saved as "pending"
    save: bool = True      # False → skip memory extraction entirely


class ChatResponse(BaseModel):
    answer: str
    sources: list
    memory_candidates: List[dict] = []
    memories_extracted: int = 0
    pending_review: bool = False
    # Tool confirmation fields (only set when a write action needs confirmation)
    requires_confirmation: bool = False
    action_id: Optional[str] = None
    action_summary: Optional[str] = None
    tool_name: Optional[str] = None
    timings: dict = {}


@router.post("/chat", response_model=ChatResponse)
async def chat(
    req: ChatRequest,
    background_tasks: BackgroundTasks,
    pipeline: Pipeline = Depends(get_pipeline_dep),
):
    t_start = time.perf_counter()

    # ── Fast path: tool routing → retrieve → LLM (non-blocking thread pool) ──
    result = await run_in_threadpool(pipeline.fast_answer, req.message)

    t_answer = time.perf_counter() - t_start

    # ── If a write tool needs confirmation, skip background learning ──────────
    requires_confirmation = result.get("requires_confirmation", False)

    if req.save and not requires_confirmation:
        memory_status = "pending" if req.review else "approved"
        background_tasks.add_task(
            pipeline.background_learn,
            req.message,
            req.source,
            memory_status,
        )

    t_total = time.perf_counter() - t_start
    log.info(
        "chat: answer=%.2fs bg_scheduled=%.3fs total=%.2fs tool=%s",
        t_answer,
        t_total - t_answer,
        t_total,
        result.get("tool_name", "-"),
    )

    return ChatResponse(
        answer=result["answer"],
        sources=result.get("sources", []),
        memory_candidates=[],
        memories_extracted=0,
        pending_review=req.review and req.save and not requires_confirmation,
        requires_confirmation=requires_confirmation,
        action_id=result.get("action_id"),
        action_summary=result.get("action_summary"),
        tool_name=result.get("tool_name"),
        timings=result.get("timings", {}),
    )
