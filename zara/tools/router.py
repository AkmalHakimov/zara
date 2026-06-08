"""
Tool intent router.

detect_intent(message) → intent string or None (fast, no LLM)
route(message) → ToolResult or None

If a tool intent is detected:
  - READ tools → execute immediately, return ToolResult
  - WRITE tools → build preview, store pending, return ToolResult with requires_confirmation=True
If no intent matched → return None (pipeline falls through to LLM with memory context)

Pending store: in-memory dict {action_id: {payload, tool, expires_at}}
"""
from __future__ import annotations
import re
import time
import uuid
from typing import Optional

from zara.tools.base import ToolResult, get_tool, AccessLevel


# ── Pending confirmation store ───────────────────────────────────────────────

_PENDING: dict[str, dict] = {}   # action_id → {tool, payload, expires_at}
_PENDING_TTL = 300.0              # 5 minutes


def store_pending(tool_name: str, payload: dict) -> str:
    action_id = uuid.uuid4().hex[:12]
    _PENDING[action_id] = {
        "tool":       tool_name,
        "payload":    payload,
        "expires_at": time.monotonic() + _PENDING_TTL,
    }
    return action_id


def consume_pending(action_id: str) -> Optional[dict]:
    """Pop and return a pending action if valid, else None."""
    entry = _PENDING.pop(action_id, None)
    if entry and time.monotonic() < entry["expires_at"]:
        return entry
    return None


def get_pending_ids() -> list[str]:
    """Return all non-expired pending action IDs."""
    now = time.monotonic()
    return [k for k, v in _PENDING.items() if v["expires_at"] > now]


# ── Intent patterns ──────────────────────────────────────────────────────────

_INTENTS: list[tuple[str, list[str]]] = [
    # (intent, [patterns])  — first match wins
    ("weather", [
        r"\bweather\b",
        r"\bforecast\b",
        r"\btemperature\b",
        r"\braining\b",
        r"\bsnowing\b",
        r"\bsunny\b",
        r"\bhow (?:hot|cold|warm)\b",
        r"\bwhat'?s? it like (?:in|outside)\b",
    ]),
    ("calendar_read", [
        r"\bmy (?:schedule|calendar|events|meetings|agenda)\b",
        r"\bwhat(?:'s| is) (?:on )?(?:my )?(?:calendar|schedule)\b",
        r"\bupcoming (?:events|meetings)\b",
        r"\bdo i have (?:anything|something|meetings)\b",
        r"\bam i free\b",
        r"\bwhat do i have (?:today|tomorrow|this week)\b",
    ]),
    ("calendar_create", [
        r"\bschedule\b.{0,40}\b(?:with|for|at|on)\b",
        r"\bbook\b.{0,30}\b(?:meeting|call|coffee|lunch|dinner)\b",
        r"\bset up\b.{0,30}\b(?:meeting|call|time)\b",
        r"\badd (?:to (?:my )?calendar|an? event|a meeting)\b",
        r"\bcreate (?:an? )?event\b",
        r"\bremind me\b.{0,30}\b(?:at|on|to)\b",
    ]),
    ("web_search", [
        r"\bsearch (?:for|the web for|online for)\b",
        r"\blook(?:ing)? up\b",
        r"\bgoogle\b.{0,40}\bfor\b",
        r"\bfind (?:info|information|details|articles?) (?:about|on)\b",
        r"\blatest (?:news|articles?|info) (?:on|about)\b",
        r"\bwhat(?:'s| is) (?:the )?(?:latest|current|recent)\b",
    ]),
    ("github", [
        r"\b(?:my )?(?:github|repo|repos|repository|repositories)\b",
        r"\bopen (?:issues?|prs?|pull requests?)\b",
        r"\bcreate (?:an? )?(?:issue|pr|pull request)\b",
        r"\bgithub issues?\b",
    ]),
    ("gmail_search", [
        r"\bmy (?:emails?|inbox|messages?|mail)\b",
        r"\bcheck (?:my )?(?:email|inbox|mail)\b",
        r"\bany (?:emails?|messages?) from\b",
        r"\bsearch (?:my )?(?:email|inbox|mail)\b",
        r"\bunread emails?\b",
    ]),
    ("gmail_draft", [
        r"\bsend (?:an? )?(?:email|message|mail)\b",
        r"\bwrite (?:an? )?(?:email|message|mail) to\b",
        r"\bdraft (?:an? )?(?:email|message|reply)\b",
        r"\breply to\b.{0,20}\b(?:email|message)\b",
    ]),
]

# Compile once
_COMPILED: list[tuple[str, list[re.Pattern]]] = [
    (intent, [re.compile(p, re.I) for p in patterns])
    for intent, patterns in _INTENTS
]

# Quick bypass: if message matches these, don't try tools at all
_BYPASS: list[re.Pattern] = [
    re.compile(p, re.I) for p in [
        r"^(?:hi|hey|hello|sup|yo|what'?s? up|how are you|morning|good morning)\b",
        r"^(?:thanks?|ty|thx|great|nice|cool|ok|okay|got it|perfect)\b",
        r"\bremember (?:that|this|when|how)\b",
        r"\btell me about\b.{0,30}\b(?:yourself|zara)\b",
    ]
]


def detect_intent(message: str) -> Optional[str]:
    """Return the first matched intent or None. Fast — no LLM."""
    msg = message.strip()
    if len(msg) < 4:
        return None
    # Bypass obvious non-tool messages first
    for pat in _BYPASS:
        if pat.search(msg):
            return None
    for intent, patterns in _COMPILED:
        for pat in patterns:
            if pat.search(msg):
                return intent
    return None


# ── Tool dispatch ─────────────────────────────────────────────────────────────

def route(message: str) -> Optional[ToolResult]:
    """
    Detect intent and dispatch to the right tool.
    Returns ToolResult if a tool handled it, None to fall through to LLM.
    """
    intent = detect_intent(message)
    if not intent:
        return None

    # Check for pending confirmation (user said 'yes'/'confirm' to a write action)
    if _is_confirmation(message):
        ids = get_pending_ids()
        if ids:
            return _execute_pending(ids[-1])  # most recent

    handlers = {
        "weather":        _handle_weather,
        "calendar_read":  _handle_calendar_read,
        "calendar_create": _handle_calendar_create,
        "web_search":     _handle_web_search,
        "github":         _handle_github,
        "gmail_search":   _handle_gmail_search,
        "gmail_draft":    _handle_gmail_draft,
    }
    handler = handlers.get(intent)
    if handler:
        return handler(message)
    return None


def route_confirmation(action_id: str) -> Optional[ToolResult]:
    """Execute a pending write action by its ID. Called from API confirm endpoint."""
    return _execute_pending(action_id)


def _is_confirmation(message: str) -> bool:
    msg = message.strip().lower()
    return bool(re.match(r"^(?:yes|y|confirm|ok|sure|go ahead|do it|yep|yup|yeah)[\s\.,!]*$", msg))


def _execute_pending(action_id: str) -> Optional[ToolResult]:
    entry = consume_pending(action_id)
    if not entry:
        return ToolResult(
            success=False,
            formatted="no pending action found (it may have expired). please repeat your request.",
        )
    tool = get_tool(entry["tool"])
    if not tool:
        return ToolResult(success=False, error=f"tool '{entry['tool']}' not found")
    return tool.run(confirmed=True, **entry["payload"])


# ── Per-intent handlers ───────────────────────────────────────────────────────

def _handle_weather(message: str) -> Optional[ToolResult]:
    from zara.tools.weather import WeatherTool, _extract_location
    tool = get_tool("weather")
    if tool is None:
        tool = WeatherTool()
    location = _extract_location(message)
    if not location:
        return None  # let LLM ask for clarification
    return tool.run(location=location)


def _handle_calendar_read(message: str) -> Optional[ToolResult]:
    tool = get_tool("calendar_read")
    if tool is None:
        return _not_connected("calendar")
    result = tool.run()
    if not result.success:
        return result
    # Format for LLM context instead of raw data
    events = result.data or []
    if not events:
        return ToolResult(success=True, formatted="your calendar is clear — no upcoming events.", tool_name="calendar_read")
    lines = ["**upcoming events:**"]
    for e in events[:8]:
        start = e.get("start", "")[:16].replace("T", " ")
        lines.append(f"- {e.get('summary', '(untitled)')} — {start}")
    return ToolResult(success=True, formatted="\n".join(lines), tool_name="calendar_read")


def _handle_calendar_create(message: str) -> Optional[ToolResult]:
    tool = get_tool("calendar_create")
    if tool is None:
        return _not_connected("calendar")
    # Let LLM extract fields — return None to blend tool hint into context
    return None   # handled inline via propose/confirm API flow from frontend


def _handle_web_search(message: str) -> Optional[ToolResult]:
    tool = get_tool("web_search")
    if tool is None:
        return _not_connected("web search")
    # Extract query: strip leading search verbs
    query = re.sub(
        r"^(?:search(?: (?:for|the web for|online for))?|look(?:ing)? up|google(?: for)?|find info (?:about|on)|find (?:information|details|articles?) (?:about|on))\s*",
        "", message, flags=re.I,
    ).strip(" ?!.,")
    if not query:
        query = message
    return tool.run(query=query)


def _handle_github(message: str) -> Optional[ToolResult]:
    tool = get_tool("github")
    if tool is None:
        return _not_connected("github")
    return tool.run(message=message)


def _handle_gmail_search(message: str) -> Optional[ToolResult]:
    tool = get_tool("gmail_search")
    if tool is None:
        return _not_connected("gmail")
    # Extract query hint
    q = re.search(r"from\s+(\w[\w\s.@]+?)(?:\?|$)", message, re.I)
    query = q.group(1).strip() if q else "is:unread"
    return tool.run(query=query)


def _handle_gmail_draft(message: str) -> Optional[ToolResult]:
    tool = get_tool("gmail_draft")
    if tool is None:
        return _not_connected("gmail")
    return None   # complex — let LLM extract fields, then propose/confirm flow


# ── Helpers ───────────────────────────────────────────────────────────────────

def _not_connected(service: str) -> ToolResult:
    return ToolResult(
        success=False,
        formatted=(
            f"i'm not connected to {service} yet. "
            f"go to tools page to enable it and follow the setup instructions."
        ),
        tool_name=service,
    )
