"""Authenticated tenant profile and style guidance."""
from fastapi import APIRouter, Depends, HTTPException

from api.deps import get_context_service, require_telegram_tenant
from api.services.memory_protocol import ContextServiceProtocol

router = APIRouter()
VALID_SECTIONS = {"about-me", "preferences", "goals", "current-projects", "writing-style"}


@router.get("/profile/{section}")
async def get_profile(
    section: str,
    tenant_id: str = Depends(require_telegram_tenant),
    context_svc: ContextServiceProtocol = Depends(get_context_service),
):
    if section not in VALID_SECTIONS:
        raise HTTPException(status_code=404, detail="Unknown profile section")
    packet = context_svc.build_context(tenant_id, "", [], 2000)
    content = packet["style"] if section == "writing-style" else packet["profile"]
    return {"section": section, "content": content}


@router.post("/profile/{section}/update")
async def update_profile_section(
    section: str,
    tenant_id: str = Depends(require_telegram_tenant),
    context_svc: ContextServiceProtocol = Depends(get_context_service),
):
    if section not in VALID_SECTIONS:
        raise HTTPException(status_code=404, detail="Unknown profile section")
    packet = context_svc.build_context(tenant_id, "", [], 2000)
    content = packet["style"] if section == "writing-style" else packet["profile"]
    return {"section": section, "updated": True, "content": content}
