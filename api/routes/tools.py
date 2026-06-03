"""GET/POST /api/tools"""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from zara.tools.base import list_tools, get_tool
from zara.tools.permissions import is_enabled, enable_tool, disable_tool
from zara.tools.calendar import CalendarCreateTool

router = APIRouter()


@router.get("/tools")
async def get_tools():
    tools = list_tools()
    for t in tools:
        t["enabled"] = is_enabled(t["name"])
    return tools


@router.post("/tools/{name}/enable")
async def enable(name: str):
    enable_tool(name)
    return {"ok": True, "name": name, "enabled": True}


@router.post("/tools/{name}/disable")
async def disable(name: str):
    disable_tool(name)
    return {"ok": True, "name": name, "enabled": False}


class CalendarProposeRequest(BaseModel):
    title: str
    date: str
    time: str = "12:00"
    duration: int = 60
    person: Optional[str] = None


@router.post("/tools/calendar/propose")
async def calendar_propose(req: CalendarProposeRequest):
    tool = CalendarCreateTool()
    result = tool.run(
        title=req.title,
        date_description=req.date,
        time_description=req.time,
        duration_minutes=req.duration,
        person=req.person,
        confirmed=False,
    )
    return {
        "preview": result.confirmation_prompt or str(result.data),
        "event_body": result.data,
        "requires_confirmation": result.requires_confirmation,
    }


class CalendarConfirmRequest(BaseModel):
    event_body: dict


@router.post("/tools/calendar/confirm")
async def calendar_confirm(req: CalendarConfirmRequest):
    tool = CalendarCreateTool()
    # event_body is the Google Calendar event dict; re-use the full create flow
    # by extracting summary/start fields and calling with confirmed=True
    eb = req.event_body
    summary = eb.get("summary", "")
    start_str = eb.get("start", {}).get("dateTime", "")
    person = None
    if eb.get("description", "").startswith("With: [["):
        person = eb["description"].removeprefix("With: [[").removesuffix("]]")
    result = tool.run(
        title=summary,
        date_description=start_str,
        person=person,
        confirmed=True,
    )
    if not result.success:
        raise HTTPException(status_code=400, detail=result.error)
    data = result.data if isinstance(result.data, dict) else {}
    return {"ok": True, "event_id": data.get("event_id", "")}
