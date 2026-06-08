"""
Google Contacts tool for Zara (read-only).
Uses People API to search contacts by name.
"""
from __future__ import annotations
import os
from pathlib import Path
from typing import Optional

from zara import config
from zara.tools.base import BaseTool, AccessLevel, ToolResult, register_tool
from zara.tools.audit import log_action
from zara.tools.permissions import is_enabled

_ENABLED_DEFAULT = os.getenv("CONTACTS_ENABLED", "true").lower() != "false"

_SCOPES = ["https://www.googleapis.com/auth/contacts.readonly"]


def _get_service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    token_path = Path(config.GOOGLE_TOKEN_PATH)
    creds_path = Path(config.GOOGLE_CREDENTIALS_PATH)

    if not creds_path.exists():
        raise FileNotFoundError("credentials.json not found.")

    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), _SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), _SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json())

    return build("people", "v1", credentials=creds)


def _is_configured() -> bool:
    return Path(config.GOOGLE_CREDENTIALS_PATH).exists()


def search_contacts(query: str, limit: int = 5) -> list[dict]:
    svc = _get_service()
    resp = svc.people().searchContacts(
        query=query,
        readMask="names,emailAddresses,phoneNumbers",
        pageSize=limit,
    ).execute()
    results = []
    for r in resp.get("results", []):
        person = r.get("person", {})
        names  = person.get("names", [{}])
        emails = person.get("emailAddresses", [{}])
        phones = person.get("phoneNumbers", [{}])
        results.append({
            "name":  names[0].get("displayName", "") if names else "",
            "email": emails[0].get("value", "") if emails else "",
            "phone": phones[0].get("value", "") if phones else "",
        })
    return results


class ContactsTool(BaseTool):
    name = "contacts"
    description = "Search Google Contacts by name (read-only)"
    access_level = AccessLevel.READ
    setup_hint = (
        "Place credentials.json in project root. "
        "Run `zara tools auth contacts` to complete OAuth."
    )

    def is_configured(self) -> bool:
        return _is_configured()

    def run(self, query: str = "", **kwargs) -> ToolResult:
        if not is_enabled(self.name, default=_ENABLED_DEFAULT):
            return ToolResult(success=False, error="contacts tool is disabled")
        if not self.is_configured():
            return ToolResult(
                success=False,
                formatted=f"contacts aren't connected yet. {self.setup_hint}",
            )
        if not query:
            return ToolResult(success=False, formatted="who are you looking for?")

        try:
            contacts = search_contacts(query)
            if not contacts:
                return ToolResult(success=True, formatted=f"no contacts found for '{query}'.", tool_name="contacts")
            lines = [f"**contacts matching '{query}':**"]
            for c in contacts:
                line = f"- **{c['name']}**"
                if c["email"]:
                    line += f"  {c['email']}"
                if c["phone"]:
                    line += f"  {c['phone']}"
                lines.append(line)
            log_action("contacts", "search", params={"query": query}, result=f"{len(contacts)} found")
            return ToolResult(success=True, formatted="\n".join(lines), tool_name="contacts")
        except Exception as e:
            log_action("contacts", "search", error=str(e))
            return ToolResult(success=False, error=f"contacts error: {e}")


register_tool(ContactsTool())
