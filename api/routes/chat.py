"""POST /api/chat"""
from __future__ import annotations
from typing import List
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.deps import get_pipeline_dep
from zara.core.pipeline import Pipeline

router = APIRouter()


class ChatRequest(BaseModel):
    message: str
    source: str = "web"
    review: bool = False   # if True, memories saved as "pending" for review


class MemoryCandidate(BaseModel):
    type: str
    text: str
    confidence: float
    links: List[str] = []


class ChatResponse(BaseModel):
    answer: str
    sources: list
    memory_candidates: List[dict] = []
    memories_extracted: int = 0
    pending_review: bool = False


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, pipeline: Pipeline = Depends(get_pipeline_dep)):
    memory_status = "pending" if req.review else "approved"

    result = pipeline.chat(
        message=req.message,
        source=req.source,
        save_memory=True,
        memory_status=memory_status,
    )

    return ChatResponse(
        answer=result["answer"],
        sources=result["sources"],
        memory_candidates=result["memory_candidates"],
        memories_extracted=result["memories_extracted"],
        pending_review=req.review and result["memories_extracted"] > 0,
    )
