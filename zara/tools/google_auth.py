"""
Shared Google OAuth2 helper for Zara.

All Google services (Calendar, Gmail, Drive, etc.) use ONE token.json
with ALL required scopes. This avoids scope conflicts when multiple
services share the same credentials file.

Usage:
    from zara.tools.google_auth import get_credentials, build_service
    svc = build_service("gmail", "v1")
    svc = build_service("calendar", "v3")
"""
from __future__ import annotations
from pathlib import Path

from zara import config

# Combined scopes for all Google services used by Zara
ALL_SCOPES = [
    # Gmail — compose covers drafts + send; readonly covers search/read
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.compose",
    # Calendar
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]


def get_credentials():
    """Return valid Google OAuth2 credentials (refresh or interactive auth as needed)."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    token_path = Path(config.GOOGLE_TOKEN_PATH)
    creds_path = Path(config.GOOGLE_CREDENTIALS_PATH)

    if not creds_path.exists():
        raise FileNotFoundError(
            f"credentials.json not found at {creds_path}. "
            "Download from Google Cloud Console → APIs & Services → Credentials."
        )

    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), ALL_SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), ALL_SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json())

    return creds


def build_service(service_name: str, version: str):
    """Build and return an authenticated Google API service client."""
    from googleapiclient.discovery import build
    return build(service_name, version, credentials=get_credentials())


def is_configured() -> bool:
    return Path(config.GOOGLE_CREDENTIALS_PATH).exists()
