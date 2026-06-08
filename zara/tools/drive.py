"""
Google Drive tool for Zara (read-only — list/search files).
"""
from __future__ import annotations
import os
from pathlib import Path

from zara import config
from zara.tools.base import BaseTool, AccessLevel, ToolResult, register_tool
from zara.tools.audit import log_action
from zara.tools.permissions import is_enabled

_ENABLED_DEFAULT = os.getenv("DRIVE_ENABLED", "true").lower() != "false"

_SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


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

    return build("drive", "v3", credentials=creds)


def _is_configured() -> bool:
    return Path(config.GOOGLE_CREDENTIALS_PATH).exists()


def search_files(query: str, limit: int = 10) -> list[dict]:
    svc = _get_service()
    q = f"name contains '{query}' and trashed=false"
    resp = svc.files().list(
        q=q,
        pageSize=limit,
        fields="files(id, name, mimeType, modifiedTime, webViewLink)",
        orderBy="modifiedTime desc",
    ).execute()
    return [
        {
            "name":     f["name"],
            "type":     f.get("mimeType", "").split(".")[-1],
            "modified": f.get("modifiedTime", "")[:10],
            "url":      f.get("webViewLink", ""),
        }
        for f in resp.get("files", [])
    ]


class DriveTool(BaseTool):
    name = "drive"
    description = "Search Google Drive files (read-only)"
    access_level = AccessLevel.READ
    setup_hint = (
        "Place credentials.json in project root. "
        "Run `zara tools auth drive` to complete OAuth."
    )

    def is_configured(self) -> bool:
        return _is_configured()

    def run(self, query: str = "", **kwargs) -> ToolResult:
        if not is_enabled(self.name, default=_ENABLED_DEFAULT):
            return ToolResult(success=False, error="drive tool is disabled")
        if not self.is_configured():
            return ToolResult(
                success=False,
                formatted=f"drive isn't connected yet. {self.setup_hint}",
            )
        if not query:
            return ToolResult(success=False, formatted="what file are you looking for?")

        try:
            files = search_files(query)
            if not files:
                return ToolResult(success=True, formatted=f"no drive files found for '{query}'.", tool_name="drive")
            lines = [f"**drive files matching '{query}':**"]
            for f in files:
                url_part = f"  [open]({f['url']})" if f["url"] else ""
                lines.append(f"- **{f['name']}** ({f['modified']}){url_part}")
            log_action("drive", "search", params={"query": query}, result=f"{len(files)} files")
            return ToolResult(success=True, formatted="\n".join(lines), tool_name="drive")
        except Exception as e:
            log_action("drive", "search", error=str(e))
            return ToolResult(success=False, error=f"drive error: {e}")


register_tool(DriveTool())
