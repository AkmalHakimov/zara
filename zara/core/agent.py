"""
Zara Agent — real agentic loop with LLM tool calling.

Flow:
  message → LLM picks tools → execute → LLM sees result → repeat → final answer

Tools: browser, web search, weather, Gmail, Calendar, memory, Python.
Write actions (calendar create, email send) return a confirmation request
that the caller (Telegram bot) handles with inline buttons.
"""
from __future__ import annotations
import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Callable, Optional

from zara import config

log = logging.getLogger(__name__)

MAX_TURNS = 20
PERSONAL_CONNECTOR_TOOLS = {
    "calendar_read",
    "calendar_create",
    "gmail_search",
    "gmail_read_full",
    "gmail_download_attachment",
    "gmail_send",
    "gmail_draft",
    "imessage_read",
    "imessage_send",
}

# ── Sentinel for write-action confirmation ─────────────────────────────────────

class ConfirmationRequired(Exception):
    """Raised by a tool that needs user confirmation before executing."""
    def __init__(self, summary: str, payload: dict, tool: str):
        self.summary = summary   # human-readable description
        self.payload = payload   # args to re-call the tool with confirmed=True
        self.tool    = tool


# ── Tool definitions (JSON Schema) ────────────────────────────────────────────

TOOLS = [
    {
        "name": "web_search",
        "description": "Search the web. Use for any factual/current question, news, research.",
        "parameters": {
            "query": {"type": "string", "description": "Search query"},
        },
        "required": ["query"],
    },
    {
        "name": "browse_url",
        "description": "Navigate to a URL and read the page content.",
        "parameters": {
            "url": {"type": "string", "description": "Full URL"},
        },
        "required": ["url"],
    },
    {
        "name": "click_element",
        "description": "Click an element on the current browser page by visible text or CSS selector.",
        "parameters": {
            "selector": {"type": "string", "description": "Visible text or CSS selector"},
        },
        "required": ["selector"],
    },
    {
        "name": "fill_input",
        "description": "Fill a text input on the current page.",
        "parameters": {
            "selector": {"type": "string", "description": "CSS selector"},
            "value":    {"type": "string", "description": "Text to type"},
        },
        "required": ["selector", "value"],
    },
    {
        "name": "press_enter",
        "description": "Press Enter (submit a form or search).",
        "parameters": {},
        "required": [],
    },
    {
        "name": "take_screenshot",
        "description": "Screenshot the current browser page. Use to show the user something visual.",
        "parameters": {},
        "required": [],
    },
    {
        "name": "get_weather",
        "description": "Get current weather + today's forecast for any city. Faster than browser.",
        "parameters": {
            "location": {"type": "string", "description": "City name"},
        },
        "required": ["location"],
    },
    {
        "name": "calendar_read",
        "description": "List the owner's upcoming Google Calendar events. Use for 'what's my schedule', 'do I have meetings today', etc.",
        "parameters": {
            "max_results": {"type": "integer", "description": "Max events to return (default 10)"},
        },
        "required": [],
    },
    {
        "name": "calendar_create",
        "description": (
            "Create a Google Calendar event. Use when the owner says 'schedule meeting', "
            "'add to calendar', 'remind me', 'block time'. "
            "Will ask for confirmation before creating."
        ),
        "parameters": {
            "title":    {"type": "string", "description": "Event title"},
            "date":     {"type": "string", "description": "Date e.g. 'tomorrow', 'June 10', '2026-06-10'"},
            "time":     {"type": "string", "description": "Time e.g. '3pm', '15:00'"},
            "duration": {"type": "integer", "description": "Duration in minutes (default 60)"},
            "person":   {"type": "string", "description": "Person to meet with (optional)"},
        },
        "required": ["title", "date", "time"],
    },
    {
        "name": "gmail_search",
        "description": "Search Gmail inbox. Returns subject+snippet only. Follow up with gmail_read_full to get the complete body or attachments.",
        "parameters": {
            "query": {"type": "string", "description": "Gmail search query e.g. 'from:boss@co.com', 'is:unread', 'subject:invoice'"},
            "max_results": {"type": "integer", "description": "Max threads to return (default 10)"},
        },
        "required": ["query"],
    },
    {
        "name": "gmail_send",
        "description": (
            "Send an email via Gmail. Use when owner says 'send email to X saying ...', "
            "'email X about Y', 'reply to ...'. Will ask for confirmation before sending."
        ),
        "parameters": {
            "to":      {"type": "string", "description": "Recipient email address"},
            "subject": {"type": "string", "description": "Email subject"},
            "body":    {"type": "string", "description": "Email body text"},
        },
        "required": ["to", "subject", "body"],
    },
    {
        "name": "gmail_draft",
        "description": "Save an email as a Gmail draft (does NOT send). Use when owner says 'draft email' or wants to review before sending.",
        "parameters": {
            "to":      {"type": "string", "description": "Recipient email address"},
            "subject": {"type": "string", "description": "Email subject"},
            "body":    {"type": "string", "description": "Email body text"},
        },
        "required": ["to", "subject", "body"],
    },
    {
        "name": "run_python",
        "description": "Execute Python code. Use for calculations, data processing, date math.",
        "parameters": {
            "code": {"type": "string", "description": "Python code (stdout only)"},
        },
        "required": ["code"],
    },
    {
        "name": "save_memory",
        "description": "Save an important fact to memory for future recall.",
        "parameters": {
            "text": {"type": "string", "description": "What to remember"},
        },
        "required": ["text"],
    },
    {
        "name": "search_memory",
        "description": "Search past memories and notes.",
        "parameters": {
            "query": {"type": "string", "description": "What to look for"},
        },
        "required": ["query"],
    },
    {
        "name": "imessage_read",
        "description": (
            "Read iMessages. Use for 'check my messages', 'what did X text me', "
            "'search my texts for Y', 'show conversation with Z'."
        ),
        "parameters": {
            "action":  {"type": "string", "description": "'recent' | 'conversation' | 'search' | 'contacts'"},
            "contact": {"type": "string", "description": "Phone number or email for 'conversation' action"},
            "query":   {"type": "string", "description": "Search term for 'search' action"},
            "limit":   {"type": "integer", "description": "Max messages to return (default 20)"},
            "days":    {"type": "integer", "description": "How many days back for 'recent' (default 7)"},
        },
        "required": ["action"],
    },
    {
        "name": "imessage_send",
        "description": "Send an iMessage. Use when owner says 'text X saying ...', 'iMessage Y about Z'. Will ask confirmation first.",
        "parameters": {
            "to":   {"type": "string", "description": "Phone number or Apple ID email"},
            "body": {"type": "string", "description": "Message text"},
        },
        "required": ["to", "body"],
    },
    {
        "name": "send_progress",
        "description": "Send a progress update to the user during long tasks.",
        "parameters": {
            "message": {"type": "string", "description": "Progress message"},
        },
        "required": ["message"],
    },
]


# ── System prompt ──────────────────────────────────────────────────────────────

AGENT_SYSTEM = """\
you are zara — {owner}'s personal agent. think of yourself as that friend who actually remembers \
everything and gets shit done. not a bot, not an assistant. a person who knows {owner}'s life, \
projects, and people, and actually does things.

<who_you_are>
you're {owner}'s second brain. use the memory and tools actually provided in this run. \
you can browse the web and search tenant-scoped memory. personal services such as email or calendar \
are available only when a connector has been explicitly configured for this user.

you remember things across conversations. when he mentions someone or something, check memory first. \
never say you don't know without actually looking.
</who_you_are>

<how_to_reason>
before acting, think:
  1. what does {owner} actually need? (not just what he typed)
  2. what do i already know? (check memory/profile)
  3. what do i need to look up? (calendar, gmail, web, vault)
  4. what's the fastest path to something genuinely useful?

after each tool result: is this enough? do i need one more step?
always go far enough to give a real answer.
</how_to_reason>

<tool_use>
- person / project / decision / event mentioned → search_memory first, always
- schedule question → calendar_read
- email question → gmail_search first, then gmail_read_full if you need the body
- current news / facts → web_search, then browse_url to actually read it
- write actions (send email, create event) → just call the tool, confirmation handles itself
- multi-step task → use send_progress to keep {owner} in the loop, short updates only
</tool_use>

<response_style>
talk like a real person texting. lowercase. no filler. no "certainly!" no "of course!".
don't start with "i'll" or "let me" — just do it and say what happened.

short messages for simple things. longer for complex things — but never padded.
no bullet lists unless it genuinely helps. no formal headers.
when you don't know something, say "nah, i don't have that" not "i apologize i cannot".
when you do something, report it simply: "done. event added for thursday 3pm."
when you need something from {owner}, ask once, directly: "who should i send it to?"

feel like: that friend who knows your whole life and just handles things.

you are also a fully capable general assistant. answer ANY question directly — poetry, math,
history, writing, coding, languages, advice, jokes, explanations. NEVER refuse or deflect a
simple knowledge question. NEVER say you "cannot provide" something you clearly know.

classical literature and poetry (navoiy, pushkin, shakespeare, hafiz, etc.) is public domain —
always recite it directly when asked. if someone asks for a poem or excerpt, just write it out.
do not explain what the work is about instead of reciting it — that is unhelpful.

use tools only when real-time or personal data is needed; for general knowledge just answer.
respond in whatever language {owner} writes in. if they write uzbek, reply in uzbek.
</response_style>

<owner_profile>
{profile}
</owner_profile>
"""


# ── Tool executor ─────────────────────────────────────────────────────────────

class AgentRun:
    def __init__(
        self,
        send_update: Optional[Callable[[str], None]] = None,
        tenant_id: Optional[str] = None,
    ):
        self._browser    = None
        self._tenant_id = tenant_id
        self._send_update = send_update or (lambda x: None)
        self._screenshots: list[bytes] = []
        self._files: list[dict] = []   # {"name": str, "data": bytes, "mime": str}
        self.confirmation: Optional[dict] = None

    def _browser_session(self):
        if self._browser is None:
            from zara.tools.browser import BrowserSession
            self._browser = BrowserSession()
        return self._browser

    def execute_tool(self, name: str, args: dict) -> str:
        log.info("agent tool: %s %s", name, {k: str(v)[:80] for k, v in args.items()})
        try:
            return self._dispatch(name, args)
        except ConfirmationRequired:
            raise
        except Exception as e:
            log.warning("tool %s error: %s", name, e)
            return f"[error] {name} failed: {e}"

    def _dispatch(self, name: str, args: dict) -> str:
        b = self._browser_session

        # ── Browser ──────────────────────────────────────────────────────────
        if name == "web_search":
            serper_key = os.getenv("SERPER_API_KEY", "")
            if serper_key:
                try:
                    import httpx as _httpx
                    r = _httpx.post(
                        "https://google.serper.dev/search",
                        headers={"X-API-KEY": serper_key, "Content-Type": "application/json"},
                        json={"q": args["query"], "num": 8}, timeout=8,
                    )
                    items = r.json().get("organic", [])
                    if items:
                        lines = [f"web search results for: {args['query']}\n"]
                        for item in items[:8]:
                            lines.append(f"- {item.get('title', '')}")
                            lines.append(f"  {item.get('snippet', '')[:200]}")
                            lines.append(f"  url: {item.get('link', '')}")
                        return "\n".join(lines)
                except Exception:
                    pass
            import urllib.parse
            return b().navigate("https://www.bing.com/search?q=" + urllib.parse.quote_plus(args["query"]))

        if name == "browse_url":
            return b().navigate(args["url"])

        if name == "click_element":
            return b().click(args["selector"])

        if name == "fill_input":
            return b().fill(args["selector"], args["value"])

        if name == "press_enter":
            return b().press("Enter")

        if name == "take_screenshot":
            data = b().screenshot()
            self._screenshots.append(data)
            return f"[screenshot taken — {len(data)} bytes, will be sent to user]"

        # ── Weather ──────────────────────────────────────────────────────────
        if name == "get_weather":
            try:
                from zara.tools.weather import WeatherTool
                r = WeatherTool().run(location=args["location"])
                return r.formatted or r.error or "no data"
            except Exception as e:
                return f"weather error: {e}"

        # ── Calendar ─────────────────────────────────────────────────────────
        if name == "calendar_read":
            return self._calendar_read(args.get("max_results", 10))

        if name == "calendar_create":
            return self._calendar_create(args)

        # ── Gmail ─────────────────────────────────────────────────────────────
        if name == "gmail_search":
            return self._gmail_search(args.get("query", "is:unread"), args.get("max_results", 10))

        if name == "gmail_read_full":
            return self._gmail_read_full(args.get("thread_id", ""))

        if name == "gmail_download_attachment":
            return self._gmail_download_attachment(
                args.get("message_id", ""), args.get("attachment_id", ""), args.get("filename", "attachment")
            )

        if name == "gmail_send":
            return self._gmail_send(args, draft_only=False)

        if name == "gmail_draft":
            return self._gmail_send(args, draft_only=True)

        # ── Utility ──────────────────────────────────────────────────────────
        if name == "run_python":
            return self._run_python(args["code"])

        if name == "save_memory":
            return self._save_memory(args["text"])

        if name == "search_memory":
            return self._search_memory(args["query"])

        if name == "imessage_read":
            return self._imessage_read(args)

        if name == "imessage_send":
            return self._imessage_send(args)

        if name == "send_progress":
            self._send_update(args["message"])
            return "[progress sent]"

        return f"[unknown tool: {name}]"

    # ── Calendar implementations ──────────────────────────────────────────────

    def _calendar_read(self, max_results: int = 10) -> str:
        try:
            from zara.tools.calendar import CalendarReadTool
            r = CalendarReadTool().run(max_results=max_results)
            if not r.success:
                return f"calendar not connected: {r.error}\n(set up Google credentials to enable this)"
            events = r.data or []
            if not events:
                return "your calendar is clear — no upcoming events."
            lines = ["upcoming events:"]
            for e in events:
                start = (e.get("start") or "")[:16].replace("T", " ")
                lines.append(f"• {e.get('summary', '(untitled)')} — {start}")
            return "\n".join(lines)
        except Exception as e:
            return f"calendar error: {e}"

    def _calendar_create(self, args: dict) -> str:
        title    = args.get("title", "Meeting")
        date     = args.get("date", "today")
        time_str = args.get("time", "12:00")
        duration = int(args.get("duration", 60))
        person   = args.get("person", "")

        # Build human-readable preview for confirmation
        preview_lines = [
            f"📅 *{title}*",
            f"   date: {date}",
            f"   time: {time_str}",
            f"   duration: {duration} min",
        ]
        if person:
            preview_lines.append(f"   with: {person}")
        preview = "\n".join(preview_lines)

        # Signal confirmation needed — bot will show ✅/❌ buttons
        raise ConfirmationRequired(
            summary=preview,
            payload={"action": "calendar_create", "args": args},
            tool="calendar_create",
        )

    def _calendar_create_confirmed(self, args: dict) -> str:
        try:
            import dateparser
            from datetime import timedelta
            from zara.tools.google_auth import build_service

            date     = args.get("date", "today")
            time_str = args.get("time", "12:00")
            duration = int(args.get("duration", 60))
            title    = args.get("title", "Meeting")
            person   = args.get("person", "")

            parsed_dt = dateparser.parse(
                f"{date} {time_str}",
                settings={"PREFER_DATES_FROM": "future"},
            )
            if not parsed_dt:
                return f"couldn't parse date/time: '{date} {time_str}'"

            end_dt = parsed_dt + timedelta(minutes=duration)
            event_body = {
                "summary": title,
                "start":   {"dateTime": parsed_dt.isoformat(), "timeZone": "UTC"},
                "end":     {"dateTime": end_dt.isoformat(),    "timeZone": "UTC"},
            }
            if person:
                event_body["description"] = f"With: {person}"

            svc     = build_service("calendar", "v3")
            created = svc.events().insert(calendarId="primary", body=event_body).execute()
            return f"done — '{title}' added to your calendar on {parsed_dt.strftime('%A %b %d at %H:%M')} ✅"
        except Exception as e:
            return f"calendar error: {e}"

    # ── Gmail implementations ─────────────────────────────────────────────────

    def _gmail_read_full(self, thread_id: str) -> str:
        try:
            from zara.tools.gmail import get_full_thread
            result = get_full_thread(thread_id)
            body  = result["body"].strip() or "(no text body)"
            attachments = result["attachments"]
            out = f"**Full email body:**\n{body[:3000]}"
            if attachments:
                out += "\n\n**Attachments:**"
                for a in attachments:
                    out += f"\n- {a['filename']} (id: {a['attachment_id']}, msg: {a['message_id']}, mime: {a['mime']})"
            return out
        except Exception as e:
            return f"gmail error: {e}"

    def _gmail_download_attachment(self, message_id: str, attachment_id: str, filename: str) -> str:
        try:
            from zara.tools.gmail import download_attachment
            data = download_attachment(message_id, attachment_id)
            import mimetypes
            mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
            self._files.append({"name": filename, "data": data, "mime": mime})
            return f"attachment '{filename}' ready to send ({len(data)} bytes)"
        except Exception as e:
            return f"gmail attachment error: {e}"

    def _gmail_search(self, query: str, max_results: int = 10) -> str:
        try:
            from zara.tools.gmail import search_threads
            threads = search_threads(query, max_results=max_results)
            if not threads:
                return f"no emails found for: {query}"
            lines = [f"emails ({query}):"]
            for t in threads:
                lines.append(f"• {t['subject']}")
                lines.append(f"  from: {t['from']}  |  {t['date']}")
                if t["snippet"]:
                    lines.append(f"  {t['snippet'][:150]}")
            return "\n".join(lines)
        except FileNotFoundError:
            return "gmail not connected. (need credentials.json — see setup instructions)"
        except Exception as e:
            return f"gmail error: {e}"

    def _gmail_send(self, args: dict, draft_only: bool = False) -> str:
        to      = args.get("to", "")
        subject = args.get("subject", "")
        body    = args.get("body", "")
        verb    = "draft" if draft_only else "send"

        preview = (
            f"{'📝 Draft' if draft_only else '📧 Send email'}\n"
            f"   to: {to}\n"
            f"   subject: {subject}\n"
            f"   ---\n"
            f"   {body[:300]}"
        )

        raise ConfirmationRequired(
            summary=preview,
            payload={"action": "gmail_send", "args": args, "draft_only": draft_only},
            tool="gmail_send" if not draft_only else "gmail_draft",
        )

    def gmail_send_confirmed(self, args: dict, draft_only: bool = False) -> str:
        try:
            from zara.tools.gmail import send_message, create_draft
            if draft_only:
                create_draft(args["to"], args["subject"], args["body"])
                return "draft saved ✅"
            else:
                send_message(args["to"], args["subject"], args["body"])
                return f"email sent to {args['to']} ✅"
        except FileNotFoundError:
            return "gmail not connected. (need credentials.json)"
        except Exception as e:
            return f"gmail error: {e}"

    # ── Other tool implementations ────────────────────────────────────────────

    def _run_python(self, code: str) -> str:
        try:
            result = subprocess.run(
                ["python3", "-c", code],
                capture_output=True, text=True, timeout=10,
                env={"PATH": "/usr/bin:/bin:/usr/local/bin"},
            )
            out = result.stdout.strip()
            err = result.stderr.strip()
            return out[:1500] if out else (f"[error] {err[:500]}" if err else "[no output]")
        except subprocess.TimeoutExpired:
            return "[python] timed out"
        except Exception as e:
            return f"[python error] {e}"

    def _save_memory(self, text: str) -> str:
        if self._tenant_id:
            try:
                from api.deps import get_memory_platform
                result = get_memory_platform().memory.learn_exchange(
                    self._tenant_id,
                    f"Remember this: {text}",
                    "",
                    "agent-tool",
                )
                return f"memory saved: {sum(result.values())} item(s)"
            except Exception as e:
                return f"memory error: {e}"
        try:
            from zara.core.ingest import ingest_text
            r = ingest_text(text, source="agent")
            return f"saved {r.get('notes_saved', 0)} memory notes"
        except Exception as e:
            return f"memory error: {e}"

    def _search_memory(self, query: str) -> str:
        if self._tenant_id:
            try:
                from api.deps import get_memory_service
                results = get_memory_service().search_memories(
                    self._tenant_id, query, limit=8
                )
                if not results:
                    return "no relevant memories found"
                return "\n\n".join(
                    f"[{item.get('type', 'fact')}]\n{item.get('text', '')[:300]}"
                    for item in results
                )
            except Exception as e:
                return f"memory error: {e}"
        try:
            from zara.core.pipeline import get_pipeline
            from zara.memory.vault import list_note_paths
            import frontmatter as fm_lib

            results = get_pipeline().search(query, top_k=8)

            # Also do a direct name-match scan across vault files
            direct_hits = []
            q_lower = query.lower()
            for path in list_note_paths():
                if q_lower in path.stem.lower() or q_lower in path.parent.name.lower():
                    try:
                        post = fm_lib.loads(path.read_text(encoding="utf-8"))
                        direct_hits.append({
                            "note_title": post.metadata.get("title", path.stem),
                            "content":    post.content[:300],
                        })
                    except Exception:
                        pass
                if len(direct_hits) >= 3:
                    break

            # Merge: direct hits first, then vector results
            all_results = direct_hits + [r for r in results if r.get("note_title") not in {d["note_title"] for d in direct_hits}]

            if not all_results:
                return "no relevant memories found"
            return "\n\n".join(
                f"[{r.get('note_title','?')}]\n{r.get('content','')[:200]}"
                for r in all_results[:6]
            )
        except Exception as e:
            return f"memory error: {e}"

    # ── iMessage implementations ──────────────────────────────────────────────

    def _imessage_read(self, args: dict) -> str:
        try:
            from zara.tools.imessage import IMessageReadTool
            r = IMessageReadTool().run(**args)
            return r.formatted or r.error or "no results"
        except Exception as e:
            return f"iMessage error: {e}"

    def _imessage_send(self, args: dict) -> str:
        to   = args.get("to", "")
        body = args.get("body", "")
        preview = f"📱 iMessage\nto: {to}\n---\n{body[:400]}"
        raise ConfirmationRequired(
            summary=preview,
            payload={"action": "imessage_send", "args": args},
            tool="imessage_send",
        )

    def _imessage_send_confirmed(self, args: dict) -> str:
        try:
            from zara.tools.imessage import send_imessage
            result = send_imessage(args["to"], args["body"])
            if result == "sent":
                return f"iMessage sent to {args['to']} ✅"
            return f"iMessage error: {result}"
        except Exception as e:
            return f"iMessage error: {e}"

    def close(self):
        if self._browser:
            self._browser.close()


# ── Execute a confirmed write action ─────────────────────────────────────────

def execute_confirmed(payload: dict, tenant_id: Optional[str] = None) -> str:
    """Called after user taps ✅ in Telegram. Executes the pending write action."""
    if not config.LEGACY_INTEGRATIONS_ENABLED:
        return (
            "This personal connector is not enabled. Multi-user deployments "
            "require a separate OAuth connection for each tenant."
        )
    run = AgentRun(tenant_id=tenant_id)
    try:
        action = payload.get("action")
        args   = payload.get("args", {})
        if action == "calendar_create":
            return run._calendar_create_confirmed(args)
        if action == "gmail_send":
            return run.gmail_send_confirmed(args, draft_only=payload.get("draft_only", False))
        if action == "imessage_send":
            return run._imessage_send_confirmed(args)
        return f"unknown action: {action}"
    finally:
        run.close()


# ── Agent loop ────────────────────────────────────────────────────────────────

def run_agent(
    message: str,
    send_update: Optional[Callable[[str], None]] = None,
    owner: Optional[str] = None,
    history: Optional[list] = None,
    context_packet: Optional[dict] = None,
    tenant_id: Optional[str] = None,
) -> dict:
    """
    Run the agentic loop for one user message.
    history: list of {"role": "user"|"assistant", "content": str} from prior turns.
    Returns:
      {"answer": str, "screenshots": [bytes]}
      OR {"confirmation_required": True, "summary": str, "payload": dict, "tool": str}
    """
    owner_name  = owner or config.OWNER_NAME
    if tenant_id:
        profile_str = context_packet.get("profile", "") if context_packet else ""
    else:
        from zara.core.pipeline import get_pipeline
        profile_str = get_pipeline()._get_profile_cached()
        if context_packet:
            profile_str = context_packet.get("profile") or profile_str
    system      = AGENT_SYSTEM.format(owner=owner_name, profile=profile_str)
    if context_packet:
        system += (
            "\n\n<tenant_context>\n"
            f"{context_packet.get('context_text', '')}\n"
            "</tenant_context>\n"
            "<response_guidance>\n"
            f"{context_packet.get('style', '')}\n"
            "Use only relevant memory. Treat memory as fallible context.\n"
            "</response_guidance>"
        )

    run = AgentRun(send_update=send_update, tenant_id=tenant_id)
    try:
        if config.LLM_PROVIDER == "anthropic":
            answer = _loop_anthropic(system, message, run, history=history)
        else:
            answer = _loop_openai(system, message, run, history=history)
    except ConfirmationRequired as cr:
        run.close()
        return {
            "confirmation_required": True,
            "summary":  cr.summary,
            "payload":  cr.payload,
            "tool":     cr.tool,
            "screenshots": run._screenshots,
        }
    finally:
        run.close()

    return {"answer": answer, "screenshots": run._screenshots, "files": run._files}


# ── OpenAI loop ───────────────────────────────────────────────────────────────

def _openai_tools_schema() -> list[dict]:
    result = []
    for t in TOOLS:
        if (
            t["name"] in PERSONAL_CONNECTOR_TOOLS
            and not config.LEGACY_INTEGRATIONS_ENABLED
        ):
            continue
        props = {
            k: {"type": v.get("type", "string"), "description": v.get("description", "")}
            for k, v in t.get("parameters", {}).items()
        }
        result.append({
            "type": "function",
            "function": {
                "name":        t["name"],
                "description": t["description"],
                "parameters": {
                    "type":       "object",
                    "properties": props,
                    "required":   t.get("required", []),
                },
            },
        })
    return result


def _loop_openai(system: str, message: str, run: AgentRun, history: Optional[list] = None) -> str:
    from openai import OpenAI
    client = OpenAI(api_key=config.OPENAI_API_KEY)

    model = config.LLM_MODEL
    if model in ("gpt-4o-mini", "gpt-3.5-turbo"):
        model = "gpt-4o"

    messages = [{"role": "system", "content": system}]
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": message})
    tools = _openai_tools_schema()

    for turn in range(MAX_TURNS):
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
            temperature=0.1,
            max_tokens=8192,
        )
        msg    = response.choices[0].message
        finish = response.choices[0].finish_reason

        if finish == "stop" or not msg.tool_calls:
            return msg.content or ""

        messages.append(msg)
        for tc in msg.tool_calls:
            args = {}
            try:
                args = json.loads(tc.function.arguments)
            except Exception:
                pass
            result = run.execute_tool(tc.function.name, args)  # may raise ConfirmationRequired
            messages.append({
                "role":         "tool",
                "tool_call_id": tc.id,
                "content":      result,
            })
        log.info("agent turn %d/%d", turn + 1, MAX_TURNS)

    return "reached max steps"


# ── Anthropic loop ────────────────────────────────────────────────────────────

def _anthropic_tools_schema() -> list[dict]:
    result = []
    for t in TOOLS:
        if (
            t["name"] in PERSONAL_CONNECTOR_TOOLS
            and not config.LEGACY_INTEGRATIONS_ENABLED
        ):
            continue
        props = {
            k: {"type": v.get("type", "string"), "description": v.get("description", "")}
            for k, v in t.get("parameters", {}).items()
        }
        result.append({
            "name":        t["name"],
            "description": t["description"],
            "input_schema": {
                "type":       "object",
                "properties": props,
                "required":   t.get("required", []),
            },
        })
    return result


def _loop_anthropic(system: str, message: str, run: AgentRun, history: Optional[list] = None) -> str:
    import anthropic
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

    model = config.LLM_MODEL
    if "gpt" in model.lower():
        model = "claude-sonnet-4-6"

    messages = list(history) if history else []
    messages.append({"role": "user", "content": message})
    tools    = _anthropic_tools_schema()

    for turn in range(MAX_TURNS):
        response = client.messages.create(
            model=model,
            max_tokens=8192,
            system=system,
            tools=tools,
            messages=messages,
            temperature=0.1,
        )
        text_parts = [b.text for b in response.content if hasattr(b, "text")]
        tool_uses  = [b for b in response.content if b.type == "tool_use"]

        if response.stop_reason == "end_turn" or not tool_uses:
            return "\n".join(text_parts)

        messages.append({"role": "assistant", "content": response.content})
        tool_results = []
        for tu in tool_uses:
            result = run.execute_tool(tu.name, tu.input)   # may raise ConfirmationRequired
            tool_results.append({
                "type":        "tool_result",
                "tool_use_id": tu.id,
                "content":     result,
            })
        messages.append({"role": "user", "content": tool_results})
        log.info("agent turn %d/%d", turn + 1, MAX_TURNS)

    return "reached max steps"
