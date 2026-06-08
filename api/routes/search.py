"""Authenticated tenant-scoped memory search."""
from fastapi import APIRouter, Depends, Query

from api.deps import get_memory_service, require_telegram_tenant
from api.services.memory_protocol import MemoryServiceProtocol

router = APIRouter()


@router.get("/search")
async def search(
    q: str = Query(...),
    top_k: int = Query(10, le=50),
    tenant_id: str = Depends(require_telegram_tenant),
    memory_svc: MemoryServiceProtocol = Depends(get_memory_service),
):
    return memory_svc.search_memories(tenant_id, q, limit=top_k)
