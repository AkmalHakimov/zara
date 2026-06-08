"""
Gmail tool for Zara.
Read: search threads, get message summaries (requires OAuth).
Write: send / draft messages (requires confirmation).

OAuth flow: run `zara tools auth gmail` to open browser and store token.json.
"""
from __future__ import annotations
import os
from typing import Optional

from zara import config
from zara.tools.base import BaseTool, AccessLevel, ToolResult, register_tool
from zara.tools.audit import log_action
from zara.tools.permissions import is_enabled

_ENABLED_DEFAULT = os.getenv("GMAIL_ENABLED", "true").lower() != "false"

# ── Auth helpers ──────────────────────────────────────────────────────────────

def _get_service(readonly: bool = True):
    from zara.tools.google_auth import build_service
    return build_service("gmail", "v1")


def _is_configured() -> bool:
    from zara.tools.google_auth import is_configured
    return is_configured()


# ── Gmail helpers ─────────────────────────────────────────────────────────────

def search_threads(query: str = "is:unread", max_results: int = 10) -> list[dict]:
    import base64, email as email_lib
    svc = _get_service()
    resp = svc.users().threads().list(userId="me", q=query, maxResults=max_results).execute()
    threads = resp.get("threads", [])
    results = []
    for t in threads:
        thread = svc.users().threads().get(userId="me", id=t["id"], format="metadata",
                                           metadataHeaders=["Subject", "From", "Date"]).execute()
        msgs = thread.get("messages", [])
        if not msgs:
            continue
        headers = {h["name"]: h["value"] for h in msgs[0].get("payload", {}).get("headers", [])}
        results.append({
            "id":      t["id"],
            "subject": headers.get("Subject", "(no subject)"),
            "from":    headers.get("From", ""),
            "date":    headers.get("Date", "")[:16],
            "snippet": msgs[0].get("snippet", "")[:200],
        })
    return results


def get_full_thread(thread_id: str) -> dict:
    """Fetch full body text + attachment list for a thread."""
    import base64
    svc = _get_service()
    thread = svc.users().threads().get(userId="me", id=thread_id, format="full").execute()
    msgs = thread.get("messages", [])
    if not msgs:
        return {"body": "", "attachments": []}

    def _extract(payload, parts_out, attach_out):
        mime = payload.get("mimeType", "")
        if mime in ("text/plain", "text/html") and not payload.get("parts"):
            data = payload.get("body", {}).get("data", "")
            if data:
                text = base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")
                if mime == "text/plain":
                    parts_out.append(text)
        for part in payload.get("parts", []):
            fname = part.get("filename", "")
            if fname:
                att_id = part.get("body", {}).get("attachmentId")
                attach_out.append({"filename": fname, "attachment_id": att_id,
                                   "message_id": msgs[0]["id"], "mime": part.get("mimeType", "")})
            else:
                _extract(part, parts_out, attach_out)

    all_body, all_attach = [], []
    for msg in msgs:
        _extract(msg.get("payload", {}), all_body, all_attach)

    return {"body": "\n\n".join(all_body)[:6000], "attachments": all_attach}


def download_attachment(message_id: str, attachment_id: str) -> bytes:
    """Download a Gmail attachment, return raw bytes."""
    import base64
    svc = _get_service()
    resp = svc.users().messages().attachments().get(
        userId="me", messageId=message_id, id=attachment_id
    ).execute()
    data = resp.get("data", "")
    return base64.urlsafe_b64decode(data + "==")


def send_message(to: str, subject: str, body: str, user_id: str = "me") -> dict:
    import base64
    from email.mime.text import MIMEText
    svc = _get_service(readonly=False)
    msg = MIMEText(body)
    msg["to"]      = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    return svc.users().messages().send(userId=user_id, body={"raw": raw}).execute()


def create_draft(to: str, subject: str, body: str, user_id: str = "me") -> dict:
    import base64
    from email.mime.text import MIMEText
    svc = _get_service(readonly=False)
    msg = MIMEText(body)
    msg["to"]      = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    return svc.users().drafts().create(userId=user_id, body={"message": {"raw": raw}}).execute()


# ── Search tool ───────────────────────────────────────────────────────────────

class GmailSearchTool(BaseTool):
    name = "gmail_search"
    description = "Search Gmail inbox (read-only)"
    access_level = AccessLevel.READ
    setup_hint = (
        "Place credentials.json from Google Cloud Console in project root. "
        "Run `zara tools auth gmail` to complete OAuth."
    )

    def is_configured(self) -> bool:
        return _is_configured()

    def run(self, query: str = "is:unread", max_results: int = 10, **kwargs) -> ToolResult:
        if not is_enabled(self.name, default=_ENABLED_DEFAULT):
            return ToolResult(success=False, error="gmail_search tool is disabled")
        if not self.is_configured():
            return ToolResult(
                success=False,
                formatted=f"gmail isn't connected yet. {self.setup_hint}",
            )
        try:
            threads = search_threads(query, max_results)
            if not threads:
                return ToolResult(success=True, formatted=f"nothing found for '{query}'.", tool_name="gmail_search")
            lines = [f"**gmail: {query}**"]
            for t in threads:
                lines.append(f"- **{t['subject']}** from {t['from']} ({t['date']})")
                if t["snippet"]:
                    lines.append(f"  {t['snippet']}")
            log_action("gmail_search", "search", params={"query": query}, result=f"{len(threads)} threads")
            return ToolResult(success=True, formatted="\n".join(lines), tool_name="gmail_search")
        except Exception as e:
            log_action("gmail_search", "search", error=str(e))
            return ToolResult(success=False, error=f"gmail error: {e}")


# ── Send / draft tool ─────────────────────────────────────────────────────────

class GmailDraftTool(BaseTool):
    name = "gmail_draft"
    description = "Draft or send an email via Gmail (requires confirmation)"
    access_level = AccessLevel.WRITE
    setup_hint = (
        "Place credentials.json from Google Cloud Console in project root. "
        "Run `zara tools auth gmail` to complete OAuth."
    )

    def is_configured(self) -> bool:
        return _is_configured()

    def run(
        self,
        to: str = "",
        subject: str = "",
        body: str = "",
        draft_only: bool = True,
        confirmed: bool = False,
        **kwargs,
    ) -> ToolResult:
        if not is_enabled(self.name, default=_ENABLED_DEFAULT):
            return ToolResult(success=False, error="gmail_draft tool is disabled")
        if not self.is_configured():
            return ToolResult(
                success=False,
                formatted=f"gmail isn't connected yet. {self.setup_hint}",
            )
        if not to or not subject:
            return ToolResult(success=False, formatted="need a recipient and subject to draft/send an email.")

        verb = "draft" if draft_only else "send"
        preview = (
            f"**{verb} email**\n"
            f"to: {to}\n"
            f"subject: {subject}\n"
            f"---\n{body[:400]}"
        )

        if not confirmed:
            from zara.tools.router import store_pending
            action_id = store_pending("gmail_draft", {
                "to": to, "subject": subject, "body": body, "draft_only": draft_only,
            })
            return ToolResult(
                success=True,
                requires_confirmation=True,
                confirmation_prompt=preview,
                action_id=action_id,
                action_summary=f"{verb} email to {to}: {subject}",
                tool_name="gmail_draft",
            )

        try:
            if draft_only:
                result = create_draft(to, subject, body)
                log_action("gmail_draft", "create_draft",
                           params={"to": to, "subject": subject}, confirmed=True)
                return ToolResult(
                    success=True,
                    formatted=f"draft saved — '{subject}' to {to}.",
                    tool_name="gmail_draft",
                )
            else:
                result = send_message(to, subject, body)
                log_action("gmail_draft", "send",
                           params={"to": to, "subject": subject}, confirmed=True)
                return ToolResult(
                    success=True,
                    formatted=f"email sent — '{subject}' to {to}.",
                    tool_name="gmail_draft",
                )
        except Exception as e:
            log_action("gmail_draft", verb, error=str(e), confirmed=True)
            return ToolResult(success=False, error=f"gmail error: {e}")


register_tool(GmailSearchTool())
register_tool(GmailDraftTool())
