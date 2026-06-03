"""GET /api/audit"""
from __future__ import annotations
from fastapi import APIRouter, Query
from zara.tools.audit import read_log

router = APIRouter()


@router.get("/audit")
async def get_audit(lines: int = Query(100, le=500)):
    content = read_log(lines=lines)
    return {"log": content}
