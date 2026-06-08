"""POST /api/research — safe web research with citations."""
from __future__ import annotations
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from api.services.research import research, check_url_safe, ResearchResult
from api.deps import require_telegram_tenant

log = logging.getLogger(__name__)
router = APIRouter()


class ResearchRequest(BaseModel):
    query: str


class ResearchResponse(BaseModel):
    query: str
    answer: str
    sources: list[dict]
    error: str | None = None


@router.post("/research", response_model=ResearchResponse)
async def do_research(
    req: ResearchRequest,
    _tenant_id: str = Depends(require_telegram_tenant),
):
    if not req.query or not req.query.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="query must not be empty",
        )
    if len(req.query) > 500:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="query too long (max 500 chars)",
        )

    try:
        result: ResearchResult = await run_in_threadpool(research, req.query.strip())
    except Exception as e:
        log.warning("research error: %s", e)
        raise HTTPException(status_code=500, detail=f"Research failed: {e}") from e

    return ResearchResponse(
        query=result.query,
        answer=result.answer,
        sources=[s.to_dict() for s in result.sources],
        error=result.error,
    )
