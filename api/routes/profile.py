"""GET/POST /api/profile"""
from __future__ import annotations
from fastapi import APIRouter, HTTPException

from zara.core.profile import update_profile, update_style, PROFILE_FILES, _read_or_empty

router = APIRouter()

VALID_SECTIONS = list(PROFILE_FILES.keys())


@router.get("/profile/{section}")
async def get_profile(section: str):
    if section not in VALID_SECTIONS:
        raise HTTPException(status_code=404, detail=f"Unknown section '{section}'. Valid: {VALID_SECTIONS}")
    content = _read_or_empty(PROFILE_FILES[section])
    return {"section": section, "content": content}


@router.post("/profile/{section}/update")
async def update_profile_section(section: str):
    if section not in VALID_SECTIONS:
        raise HTTPException(status_code=404, detail=f"Unknown section. Valid: {VALID_SECTIONS}")

    if section == "writing-style":
        path = update_style()
        content = _read_or_empty(PROFILE_FILES["writing-style"])
        return {"section": section, "updated": True, "content": content}

    results = update_profile(section=section)
    content = _read_or_empty(PROFILE_FILES[section])
    return {"section": section, "updated": True, "content": content}
