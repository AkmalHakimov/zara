"""
Google Calendar tool for Zara.
- read-only by default (list events)
- create event requires explicit user confirmation
- uses OAuth2; credentials stored in .env-referenced files, never in vault

Usage flow for "schedule coffee with Aziz tomorrow at 3pm":
  1. Parse intent (done by pipeline.ask → INTENT_SYSTEM prompt)
  2. extract_event_fields() fills in the struct
  3. confirm_and_create() shows preview, waits for 'y', then calls API
  4. After creation: writes a memory note + audit log entry
"""
from __future__ import annotations
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import dateparser

from zara import config
from zara.tools.base import BaseTool, AccessLevel, ToolResult, register_tool
from zara.tools.audit import log_action
from zara.tools.permissions import is_enabled


# ── Google API helpers ─────────────────────────────────────────────────────

SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]


def _get_service():
    """Return an authenticated Google Calendar service object."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds = None
    token_path = Path(config.GOOGLE_TOKEN_PATH)
    creds_path = Path(config.GOOGLE_CREDENTIALS_PATH)

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json())

    return build("calendar", "v3", credentials=creds)


# ── CalendarReadTool ───────────────────────────────────────────────────────

class CalendarReadTool(BaseTool):
    name = "calendar_read"
    description = "List upcoming Google Calendar events (read-only)"
    access_level = AccessLevel.READ

    def run(self, max_results: int = 10, **kwargs) -> ToolResult:
        if not is_enabled(self.name):
            return ToolResult(success=False, error="Tool disabled")
        try:
            service  = _get_service()
            now      = datetime.utcnow().isoformat() + "Z"
            events   = service.events().list(
                calendarId="primary",
                timeMin=now,
                maxResults=max_results,
                singleEvents=True,
                orderBy="startTime",
            ).execute()
            items = events.get("items", [])
            summary = [
                {
                    "summary": e.get("summary"),
                    "start":   e.get("start", {}).get("dateTime", e.get("start", {}).get("date")),
                    "end":     e.get("end",   {}).get("dateTime", e.get("end",   {}).get("date")),
                    "id":      e.get("id"),
                }
                for e in items
            ]
            log_action("calendar_read", "list_events", result=f"{len(items)} events")
            return ToolResult(success=True, data=summary)
        except Exception as e:
            log_action("calendar_read", "list_events", error=str(e))
            return ToolResult(success=False, error=str(e))


# ── CalendarCreateTool ─────────────────────────────────────────────────────

class CalendarCreateTool(BaseTool):
    name = "calendar_create"
    description = "Create a Google Calendar event (requires confirmation)"
    access_level = AccessLevel.WRITE

    def run(
        self,
        title: str,
        date_description: str,
        time_description: str = "12:00",
        duration_minutes: int = 60,
        person: Optional[str] = None,
        confirmed: bool = False,
        **kwargs,
    ) -> ToolResult:
        """
        Build event preview. If not confirmed, return a confirmation request.
        If confirmed=True, create the event.
        """
        if not is_enabled(self.name):
            return ToolResult(success=False, error="Tool disabled. Enable with: zara tools enable calendar_create")

        # Parse datetime
        parsed_dt = dateparser.parse(
            f"{date_description} {time_description}",
            settings={"PREFER_DATES_FROM": "future"},
        )
        if not parsed_dt:
            return ToolResult(success=False, error=f"Could not parse date/time: '{date_description} {time_description}'")

        end_dt = parsed_dt + timedelta(minutes=duration_minutes)

        event_body: Dict[str, Any] = {
            "summary": title,
            "start":   {"dateTime": parsed_dt.isoformat(), "timeZone": "UTC"},
            "end":     {"dateTime": end_dt.isoformat(),    "timeZone": "UTC"},
        }
        if person:
            event_body["description"] = f"With: [[{person}]]"

        preview = (
            f"  Title    : {title}\n"
            f"  Start    : {parsed_dt.strftime('%A, %B %d %Y at %H:%M')}\n"
            f"  End      : {end_dt.strftime('%H:%M')}\n"
            f"  Duration : {duration_minutes} min\n"
        )
        if person:
            preview += f"  Person   : {person}\n"

        if not confirmed:
            return ToolResult(
                success=True,
                requires_confirmation=True,
                confirmation_prompt=f"Create calendar event?\n{preview}\nType 'y' to confirm.",
                data={"event_body": event_body, "preview": preview, "person": person},
            )

        # ── Confirmed: create ──────────────────────────────────────────────
        try:
            service  = _get_service()
            created  = service.events().insert(calendarId="primary", body=event_body).execute()
            event_id = created.get("id", "")
            log_action(
                "calendar_create", "create_event",
                params={"title": title, "start": parsed_dt.isoformat()},
                result=f"Created event id={event_id}",
                confirmed=True,
            )

            # Write memory note
            self._write_event_note(title, parsed_dt, end_dt, person, event_id)

            return ToolResult(success=True, data={"event_id": event_id, "preview": preview})
        except Exception as e:
            log_action("calendar_create", "create_event", error=str(e), confirmed=True)
            return ToolResult(success=False, error=str(e))

    @staticmethod
    def _write_event_note(
        title: str,
        start: datetime,
        end: datetime,
        person: Optional[str],
        event_id: str,
    ) -> None:
        from zara.memory.notes import memory_to_note
        from zara.memory.models import ExtractedMemory, MemoryType
        links = [person] if person else []
        mem = ExtractedMemory(
            type=MemoryType.EVENT,
            text=f"Calendar event: {title} on {start.strftime('%Y-%m-%d %H:%M')}",
            confidence=1.0,
            links=links,
            tags=["event", "calendar"],
            source="google_calendar",
            timestamp=start,
        )
        memory_to_note(mem)


# ── Register tools ─────────────────────────────────────────────────────────

register_tool(CalendarReadTool())
register_tool(CalendarCreateTool())
