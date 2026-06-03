"""GET /api/search"""
from __future__ import annotations
from fastapi import APIRouter, Depends, Query

from api.deps import get_pipeline_dep
from zara.core.pipeline import Pipeline

router = APIRouter()


@router.get("/search")
async def search(
    q: str = Query(..., description="Search query"),
    top_k: int = Query(10, le=50),
    pipeline: Pipeline = Depends(get_pipeline_dep),
):
    results = pipeline.search(q, top_k=top_k)
    return results
