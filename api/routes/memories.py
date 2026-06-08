"""Authenticated tenant-scoped memory endpoints."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from api.deps import get_memory_service, require_telegram_tenant
from api.services.memory_protocol import MemoryServiceProtocol

router = APIRouter()


@router.get("/memories")
async def list_memories(
    status: Optional[str] = Query(None),
    type: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
    tenant_id: str = Depends(require_telegram_tenant),
    memory_svc: MemoryServiceProtocol = Depends(get_memory_service),
):
    items = memory_svc.list_memories(tenant_id, memory_type=type, limit=limit)
    if status and status != "all":
        items = [item for item in items if item.get("status") == status]
    return items


class PatchMemory(BaseModel):
    status: str


@router.patch("/memories/{memory_id}")
async def patch_memory(
    memory_id: str,
    body: PatchMemory,
    tenant_id: str = Depends(require_telegram_tenant),
    memory_svc: MemoryServiceProtocol = Depends(get_memory_service),
):
    try:
        updated = memory_svc.update_memory_status(tenant_id, memory_id, body.status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"ok": True}


@router.delete("/memories/{memory_id}")
async def delete_memory(
    memory_id: str,
    tenant_id: str = Depends(require_telegram_tenant),
    memory_svc: MemoryServiceProtocol = Depends(get_memory_service),
):
    if not memory_svc.delete_memory(tenant_id, memory_id):
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"ok": True}
