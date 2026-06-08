"""GET/POST /api/tools — tool listing, enable/disable, confirmation."""
from __future__ import annotations
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from zara import config
from zara.tools.registry import get_all_tools_info
from zara.tools.base import get_tool
from zara.tools.permissions import enable_tool, disable_tool
from zara.tools.router import route_confirmation

router = APIRouter()


@router.get("/tools")
async def get_tools():
    """Return all registered tools with enabled status and last_used."""
    return get_all_tools_info()


@router.post("/tools/{name}/enable")
async def enable(name: str):
    enable_tool(name)
    return {"ok": True, "name": name, "enabled": True}


@router.post("/tools/{name}/disable")
async def disable(name: str):
    disable_tool(name)
    return {"ok": True, "name": name, "enabled": False}


# ── Generic write-action confirmation ────────────────────────────────────────

@router.post("/tools/confirm/{action_id}")
async def confirm_action(action_id: str):
    """
    Execute a pending write action (calendar create, issue create, send email, etc.)
    by its action_id. Returns the tool result.
    """
    result = route_confirmation(action_id)
    if result is None:
        raise HTTPException(status_code=404, detail="pending action not found or expired")
    if not result.success:
        raise HTTPException(status_code=400, detail=result.error or "action failed")
    return {
        "ok":        True,
        "answer":    result.formatted or "done.",
        "tool_name": result.tool_name,
        "data":      result.data,
    }


# ── Calendar-specific propose/confirm (legacy, kept for frontend compat) ─────

class CalendarProposeRequest(BaseModel):
    title: str
    date: str
    time: str = "12:00"
    duration: int = 60
    person: Optional[str] = None


@router.post("/tools/calendar/propose")
async def calendar_propose(req: CalendarProposeRequest):
    if not config.LEGACY_INTEGRATIONS_ENABLED:
        raise HTTPException(
            status_code=410,
            detail="legacy calendar integration is disabled; configure Calendar in OpenClaw",
        )
    from zara.tools.calendar import CalendarCreateTool
    from zara.tools.router import store_pending

    tool = CalendarCreateTool()
    result = tool.run(
        title=req.title,
        date_description=req.date,
        time_description=req.time,
        duration_minutes=req.duration,
        person=req.person,
        confirmed=False,
    )
    if result.requires_confirmation and result.data:
        action_id = store_pending("calendar_create", {
            "title":            req.title,
            "date_description": req.date,
            "time_description": req.time,
            "duration_minutes": req.duration,
            "person":           req.person,
        })
        return {
            "preview":              result.data.get("preview", ""),
            "event_body":           result.data.get("event_body"),
            "requires_confirmation": True,
            "action_id":            action_id,
        }
    return {"ok": result.success, "error": result.error}
