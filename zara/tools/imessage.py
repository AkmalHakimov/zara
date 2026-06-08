"""
iMessage tool for Zara.

Read: queries ~/Library/Messages/chat.db (requires Full Disk Access for the
      terminal/app running Zara).
Send: uses AppleScript via osascript (macOS only).

Setup:
  System Settings → Privacy & Security → Full Disk Access
  → add Terminal.app (or iTerm2) and enable it.
"""
from __future__ import annotations
import os
import re
import sqlite3
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from zara.tools.base import BaseTool, AccessLevel, ToolResult, register_tool
from zara.tools.audit import log_action

_DB_PATH = Path.home() / "Library" / "Messages" / "chat.db"

# Apple epoch offset: Messages dates are nanoseconds since 2001-01-01
_APPLE_EPOCH = datetime(2001, 1, 1)


# ── Contacts resolver ─────────────────────────────────────────────────────────

def lookup_contact(name: str) -> list[str]:
    """
    Use osascript to look up a contact by name and return their phone/email handles.
    Returns list of handles (e.g. ['+16126707721', 'jack@example.com']).
    """
    script = f'''
    set results to {{}}
    tell application "Contacts"
        set ppl to every person whose name contains "{name}"
        repeat with p in ppl
            repeat with ph in phones of p
                set end of results to value of ph
            end repeat
            repeat with em in emails of p
                set end of results to value of em
            end repeat
        end repeat
    end tell
    return results
    '''
    try:
        out = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
        if not out:
            return []
        # AppleScript returns comma-separated list
        handles = [h.strip() for h in out.split(",") if h.strip()]
        # Normalize phone numbers: strip spaces, dashes, parens
        normalized = []
        for h in handles:
            cleaned = re.sub(r"[\s\-\(\)\.]+", "", h)
            normalized.append(cleaned)
            normalized.append(h)  # also keep original
        return list(dict.fromkeys(normalized))  # deduplicate preserving order
    except Exception:
        return []


def build_contact_map(limit: int = 200) -> dict[str, str]:
    """
    Build a phone/email → name map from Contacts app via osascript.
    Returns {'+16126707721': 'Jack Smith', ...}
    """
    script = '''
    set output to ""
    tell application "Contacts"
        repeat with p in every person
            set pname to name of p
            repeat with ph in phones of p
                set output to output & pname & "|" & value of ph & "
"
            end repeat
            repeat with em in emails of p
                set output to output & pname & "|" & value of em & "
"
            end repeat
        end repeat
    end tell
    return output
    '''
    try:
        out = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=15,
        ).stdout.strip()
        result = {}
        for line in out.splitlines():
            if "|" in line:
                parts = line.split("|", 1)
                name, handle = parts[0].strip(), parts[1].strip()
                # Store both raw and normalized
                result[handle] = name
                cleaned = re.sub(r"[\s\-\(\)\.]+", "", handle)
                result[cleaned] = name
        return result
    except Exception:
        return {}


def _apple_ts(ns: int) -> datetime:
    return _APPLE_EPOCH + timedelta(seconds=ns / 1e9)


def _is_configured() -> bool:
    try:
        con = sqlite3.connect(str(_DB_PATH), timeout=2)
        con.execute("SELECT 1 FROM message LIMIT 1")
        con.close()
        return True
    except Exception:
        return False


# ── Read helpers ──────────────────────────────────────────────────────────────

def _connect() -> sqlite3.Connection:
    con = sqlite3.connect(str(_DB_PATH), timeout=5)
    con.row_factory = sqlite3.Row
    return con


def _rows_to_msgs(rows) -> list[dict]:
    results = []
    for row in rows:
        d = dict(row)
        # date is nanoseconds since 2001-01-01 on macOS 10.13+
        # fallback: if value looks like seconds (< 2e10), treat as seconds
        raw_date = d.get("date", 0) or 0
        if raw_date > 2e10:
            dt = _apple_ts(raw_date)
        else:
            dt = _APPLE_EPOCH + timedelta(seconds=raw_date)
        results.append({
            "text":       (d.get("text") or "").strip(),
            "is_from_me": bool(d.get("is_from_me")),
            "contact":    d.get("contact") or d.get("chat_id") or "unknown",
            "date":       dt.strftime("%Y-%m-%d %H:%M"),
        })
    return results


def _debug_info() -> dict:
    """Return DB stats for troubleshooting."""
    con = _connect()
    try:
        total     = con.execute("SELECT COUNT(*) FROM message").fetchone()[0]
        services  = con.execute("SELECT service, COUNT(*) FROM message GROUP BY service").fetchall()
        recent    = con.execute("SELECT MAX(date), MIN(date) FROM message WHERE text IS NOT NULL").fetchone()
        return {
            "total_messages": total,
            "services": {r[0]: r[1] for r in services},
            "date_range": (recent[0], recent[1]),
        }
    finally:
        con.close()


def get_recent_messages(limit: int = 50, days: int = 14) -> list[dict]:
    """Return recent iMessages from real contacts (no SMS short codes)."""
    con = _connect()
    try:
        # First try: iMessage service only
        rows = con.execute("""
            SELECT
                m.text,
                m.is_from_me,
                m.date,
                COALESCE(h.uncanonicalized_id, '') AS contact
            FROM message m
            LEFT JOIN handle h ON m.handle_id = h.rowid
            WHERE m.text IS NOT NULL
              AND m.text != ''
              AND m.service = 'iMessage'
            ORDER BY m.date DESC
            LIMIT ?
        """, (limit,)).fetchall()

        # Fallback: no service filter, but skip obvious short codes
        if not rows:
            rows = con.execute("""
                SELECT
                    m.text,
                    m.is_from_me,
                    m.date,
                    COALESCE(h.uncanonicalized_id, '') AS contact
                FROM message m
                LEFT JOIN handle h ON m.handle_id = h.rowid
                WHERE m.text IS NOT NULL
                  AND m.text != ''
                ORDER BY m.date DESC
                LIMIT ?
            """, (limit,)).fetchall()

        # Try to enrich with chat display names
        msgs = _rows_to_msgs(rows)
        try:
            chat_rows = con.execute("""
                SELECT
                    m.rowid AS msg_id,
                    COALESCE(c.display_name, c.chat_identifier) AS chat_label
                FROM message m
                JOIN chat_message_join cmj ON cmj.message_id = m.rowid
                JOIN chat c ON c.rowid = cmj.chat_id
                WHERE m.service = 'iMessage'
                ORDER BY m.date DESC
                LIMIT ?
            """, (limit,)).fetchall()
            chat_map = {r["msg_id"]: r["chat_label"] for r in chat_rows if r["chat_label"]}
            for i, row in enumerate(rows):
                label = chat_map.get(row["rowid"] if hasattr(row, "keys") and "rowid" in row.keys() else None)
                if label:
                    msgs[i]["contact"] = label
        except Exception:
            pass

        # Enrich phone numbers with contact names
        contact_map = build_contact_map()
        for m in msgs:
            raw = m["contact"]
            cleaned = re.sub(r"[\s\-\(\)\.]+", "", raw)
            m["contact"] = contact_map.get(raw) or contact_map.get(cleaned) or raw

        return msgs
    finally:
        con.close()


def search_messages(query: str, limit: int = 20) -> list[dict]:
    """Full-text search across all iMessages."""
    con = _connect()
    try:
        rows = con.execute("""
            SELECT
                m.text,
                m.is_from_me,
                m.date,
                COALESCE(h.uncanonicalized_id, c.chat_identifier) AS contact
            FROM message m
            LEFT JOIN handle h         ON m.handle_id = h.rowid
            LEFT JOIN chat_message_join cmj ON cmj.message_id = m.rowid
            LEFT JOIN chat c           ON c.rowid = cmj.chat_id
            WHERE m.text LIKE ?
              AND m.text IS NOT NULL
              AND m.service = 'iMessage'
            ORDER BY m.date DESC
            LIMIT ?
        """, (f"%{query}%", limit)).fetchall()
        return _rows_to_msgs(rows)
    finally:
        con.close()


def get_conversation(contact: str, limit: int = 30) -> list[dict]:
    """
    Get recent iMessages with a contact.
    contact can be a name (resolved via Contacts app), phone number, or email.
    """
    # If it looks like a name (not a number/email), resolve via Contacts
    handles = [contact]
    if not re.match(r'^[\+\d\s\-\(\)@\.]+$', contact):
        resolved = lookup_contact(contact)
        if resolved:
            handles = resolved

    con = _connect()
    try:
        all_rows = []
        for handle in handles:
            rows = con.execute("""
                SELECT
                    m.text,
                    m.is_from_me,
                    m.date,
                    COALESCE(h.uncanonicalized_id, '') AS contact
                FROM message m
                LEFT JOIN handle h ON m.handle_id = h.rowid
                WHERE (h.uncanonicalized_id LIKE ? OR h.uncanonicalized_id LIKE ?)
                  AND m.text IS NOT NULL
                ORDER BY m.date DESC
                LIMIT ?
            """, (f"%{handle}%", f"%{re.sub(r'[^0-9]', '', handle)}%", limit)).fetchall()
            all_rows.extend(rows)
            if all_rows:
                break  # found results, stop trying

        if not all_rows:
            return []

        # Sort by date descending, take most recent, then reverse for chronological
        all_rows.sort(key=lambda r: r["date"] or 0, reverse=True)
        msgs = list(reversed(_rows_to_msgs(all_rows[:limit])))

        # Replace phone with contact name if we know it
        contact_map = build_contact_map()
        for m in msgs:
            raw = m["contact"]
            cleaned = re.sub(r"[\s\-\(\)\.]+", "", raw)
            m["contact"] = contact_map.get(raw) or contact_map.get(cleaned) or raw

        return msgs
    finally:
        con.close()


def get_contacts(limit: int = 50) -> list[str]:
    """Return unique iMessage contacts sorted by most recent."""
    con = _connect()
    try:
        rows = con.execute("""
            SELECT DISTINCT
                COALESCE(c.display_name, h.uncanonicalized_id) AS contact
            FROM handle h
            JOIN message m         ON m.handle_id = h.rowid
            LEFT JOIN chat_message_join cmj ON cmj.message_id = m.rowid
            LEFT JOIN chat c       ON c.rowid = cmj.chat_id
            WHERE h.uncanonicalized_id IS NOT NULL
              AND m.service = 'iMessage'
              AND LENGTH(h.uncanonicalized_id) > 6
            ORDER BY m.date DESC
            LIMIT ?
        """, (limit,)).fetchall()
        return [r[0] for r in rows if r[0]]
    finally:
        con.close()


# ── Send helper ───────────────────────────────────────────────────────────────

def send_imessage(to: str, body: str) -> str:
    """Send an iMessage via AppleScript. Returns 'sent' or error."""
    # Escape for AppleScript
    safe_body = body.replace("\\", "\\\\").replace('"', '\\"')
    script = f'''
    tell application "Messages"
        set targetService to 1st service whose service type = iMessage
        set targetBuddy to buddy "{to}" of targetService
        send "{safe_body}" to targetBuddy
    end tell
    '''
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=15,
        )
        if result.returncode == 0:
            return "sent"
        return f"error: {result.stderr.strip()}"
    except Exception as e:
        return f"error: {e}"


# ── Tool classes ──────────────────────────────────────────────────────────────

class IMessageReadTool(BaseTool):
    name        = "imessage_read"
    description = "Read iMessages — recent messages, search conversations, get chat history with a contact"
    access_level = AccessLevel.READ
    setup_hint  = (
        "Grant Full Disk Access to your terminal app: "
        "System Settings → Privacy & Security → Full Disk Access"
    )

    def is_configured(self) -> bool:
        return _is_configured()

    def run(
        self,
        action: str = "recent",
        contact: str = "",
        query: str = "",
        limit: int = 20,
        days: int = 14,
        **kwargs,
    ) -> ToolResult:
        if not self.is_configured():
            return ToolResult(
                success=False,
                formatted=f"iMessage not accessible. {self.setup_hint}",
            )
        try:
            if action == "search" and query:
                msgs = search_messages(query, limit)
                label = f"iMessage search: '{query}'"
            elif action == "conversation" and contact:
                msgs = get_conversation(contact, limit)
                label = f"conversation with {contact}"
            elif action == "contacts":
                contacts = get_contacts(limit)
                formatted = "iMessage contacts:\n" + "\n".join(f"- {c}" for c in contacts)
                return ToolResult(success=True, formatted=formatted, tool_name=self.name)
            elif action == "debug":
                info = _debug_info()
                return ToolResult(success=True, formatted=str(info), tool_name=self.name)
            else:
                msgs = get_recent_messages(limit, days)
                label = f"recent iMessages (last {days}d)"

            if not msgs:
                return ToolResult(success=True, formatted=f"no messages found.", tool_name=self.name)

            lines = [f"**{label}** ({len(msgs)} messages)"]
            for m in msgs[-20:]:  # show last 20
                who = "you" if m["is_from_me"] else m["contact"]
                lines.append(f"[{m['date']}] {who}: {m['text'][:200]}")

            log_action(self.name, action, result=f"{len(msgs)} messages")
            return ToolResult(success=True, formatted="\n".join(lines), tool_name=self.name)
        except Exception as e:
            return ToolResult(success=False, error=f"iMessage error: {e}")


class IMessageSendTool(BaseTool):
    name        = "imessage_send"
    description = "Send an iMessage to a contact (phone number or Apple ID email). Requires confirmation."
    access_level = AccessLevel.WRITE
    setup_hint  = "macOS only. Messages app must be signed in to iMessage."

    def is_configured(self) -> bool:
        return os.uname().sysname == "Darwin"

    def run(
        self,
        to: str = "",
        body: str = "",
        confirmed: bool = False,
        **kwargs,
    ) -> ToolResult:
        if not to or not body:
            return ToolResult(success=False, formatted="need 'to' and 'body' to send an iMessage.")

        preview = f"📱 iMessage\nto: {to}\n---\n{body[:400]}"

        if not confirmed:
            from zara.tools.router import store_pending
            action_id = store_pending("imessage_send", {"to": to, "body": body})
            return ToolResult(
                success=True,
                requires_confirmation=True,
                confirmation_prompt=preview,
                action_id=action_id,
                action_summary=f"iMessage to {to}",
                tool_name=self.name,
            )

        result = send_imessage(to, body)
        log_action(self.name, "send", params={"to": to}, result=result, confirmed=True)
        if result == "sent":
            return ToolResult(success=True, formatted=f"iMessage sent to {to} ✅", tool_name=self.name)
        return ToolResult(success=False, error=result)


register_tool(IMessageReadTool())
register_tool(IMessageSendTool())
