"""
Continuous learning from conversations and external sources.

After every exchange Zara extracts structured facts — people, projects,
preferences, tasks, events — and saves them as linked vault notes.
This is what populates the knowledge graph over time.
"""
from __future__ import annotations
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from zara import config

log = logging.getLogger(__name__)

_EXTRACT_SYSTEM = """\
You are a memory extraction engine for {owner}'s personal AI.

Given a conversation exchange, extract ALL meaningful facts, entities, and knowledge.
Be aggressive — if something could be useful to remember, extract it.

Return JSON with this exact structure:
{{
  "entities": [
    {{
      "type": "person|project|place|organization|tool|topic",
      "name": "exact name as mentioned",
      "facts": ["fact 1 about this entity", "fact 2"],
      "links": ["other entity names it connects to"]
    }}
  ],
  "user_facts": [
    {{
      "type": "preference|habit|goal|skill|personal|relationship",
      "text": "concrete fact about {owner}",
      "links": ["entity names related to this fact"]
    }}
  ],
  "tasks": [
    {{
      "text": "task or action item",
      "status": "pending|done",
      "links": ["related entity names"]
    }}
  ],
  "events": [
    {{
      "text": "event description",
      "when": "time string if mentioned",
      "links": ["related entity names"]
    }}
  ]
}}

Rules:
- Extract NAMES of people (first+last if given), PROJECTS, COMPANIES, TOOLS
- For each person extract relationship to {owner} and any facts
- For projects extract what they are, status, technologies
- user_facts = things you learn about {owner} from this conversation
- Return empty arrays if nothing to extract in that category
- Return valid JSON only, no explanation
"""

_EXTRACT_USER = """\
Owner: {owner}
Conversation exchange:

USER: {user_msg}

ZARA: {zara_response}

Extract all facts, entities, and knowledge from this exchange.
"""


def learn_from_exchange(
    user_msg: str,
    zara_response: str,
    source: str = "telegram",
    owner: Optional[str] = None,
    tenant_id: Optional[str] = None,
) -> dict:
    """
    Extract and save structured knowledge from one conversation exchange.
    Returns dict with counts of what was saved.
    tenant_id is accepted for forward-compatibility with the multi-tenant layer;
    the legacy vault path does not use it.
    """
    owner_name = owner or config.OWNER_NAME
    saved = {"entities": 0, "user_facts": 0, "tasks": 0, "events": 0}

    # Skip trivial exchanges
    combined = f"{user_msg} {zara_response}"
    if len(combined) < 30:
        return saved

    try:
        data = _extract(user_msg, zara_response, owner_name)
    except Exception as e:
        log.warning("learn extraction failed: %s", e)
        return saved

    now = datetime.utcnow()

    # ── Save entities (people, projects, tools, places) ─────────────────────
    for ent in data.get("entities", []):
        try:
            _save_entity(ent, source, now)
            saved["entities"] += 1
        except Exception as e:
            log.debug("save entity failed: %s", e)

    # ── Save user facts (preferences, habits, goals) ─────────────────────────
    for fact in data.get("user_facts", []):
        try:
            _save_user_fact(fact, owner_name, source, now)
            saved["user_facts"] += 1
        except Exception as e:
            log.debug("save user_fact failed: %s", e)

    # ── Save tasks ────────────────────────────────────────────────────────────
    for task in data.get("tasks", []):
        try:
            _save_task(task, source, now)
            saved["tasks"] += 1
        except Exception as e:
            log.debug("save task failed: %s", e)

    # ── Save events ───────────────────────────────────────────────────────────
    for event in data.get("events", []):
        try:
            _save_event(event, source, now)
            saved["events"] += 1
        except Exception as e:
            log.debug("save event failed: %s", e)

    log.info("learn_from_exchange: %s saved=%s", source, saved)
    return saved


def learn_from_gmail(max_threads: int = 30) -> dict:
    """
    Read recent Gmail threads and extract contacts, topics, projects.
    Called by background worker.
    """
    saved = {"threads": 0, "entities": 0}
    try:
        from zara.tools.gmail import search_threads
        threads = search_threads("is:inbox", max_results=max_threads)
    except Exception as e:
        log.warning("gmail sync failed: %s", e)
        return saved

    owner_name = config.OWNER_NAME
    now = datetime.utcnow()

    for thread in threads:
        try:
            # Build a mini-exchange from email metadata
            email_text = (
                f"Email from {thread['from']} — subject: {thread['subject']}\n"
                f"{thread['snippet']}"
            )
            data = _extract(email_text, "", owner_name)

            for ent in data.get("entities", []):
                _save_entity(ent, "gmail", now)
                saved["entities"] += 1

            # Save the email thread itself as a fact
            _save_gmail_thread(thread, now)
            saved["threads"] += 1
        except Exception as e:
            log.debug("gmail thread extract failed: %s", e)

    log.info("learn_from_gmail: %s", saved)
    return saved


# ── Internal helpers ──────────────────────────────────────────────────────────

def _extract(user_msg: str, zara_response: str, owner: str) -> dict:
    from zara.llm import client as llm
    system = _EXTRACT_SYSTEM.format(owner=owner)
    user   = _EXTRACT_USER.format(
        owner=owner,
        user_msg=user_msg[:1000],
        zara_response=zara_response[:1000],
    )
    raw = llm.chat(system, user)
    raw = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    raw = re.sub(r"\s*```$", "", raw)
    return json.loads(raw)


def _slug(text: str, maxlen: int = 50) -> str:
    s = text.lower()
    s = re.sub(r"[^\w\s-]", "", s)
    s = re.sub(r"[\s_]+", "-", s).strip("-")
    return s[:maxlen]


def _wikilinks(links: list[str]) -> str:
    return " ".join(f"[[{l}]]" for l in links if l)


def _write(path: Path, body: str, meta: dict) -> None:
    from zara.memory.vault import write_note
    path.parent.mkdir(parents=True, exist_ok=True)
    write_note(path, body, meta)


def _save_entity(ent: dict, source: str, now: datetime) -> None:
    name  = (ent.get("name") or "").strip()
    etype = ent.get("type", "topic")
    if not name or len(name) < 2:
        return

    facts = ent.get("facts", [])
    links = [l for l in ent.get("links", []) if l and l != name]

    # Choose directory based on type
    if etype == "person":
        base = config.PEOPLE_DIR
        note_type = "person"
    elif etype in ("project", "tool"):
        base = config.PROJECTS_DIR
        note_type = etype
    else:
        base = config.MEMORIES_DIR / "entities"
        note_type = etype

    slug = _slug(name)
    path = base / f"{slug}.md"

    # If note already exists, append new facts rather than overwrite
    if path.exists():
        import frontmatter as fm_lib
        post = fm_lib.loads(path.read_text(encoding="utf-8"))
        existing_body = post.content
        if facts:
            new_lines = [f"\n\n*(updated {now.strftime('%Y-%m-%d')})*"]
            for f in facts:
                if f not in existing_body:
                    new_lines.append(f"- {f}")
            if len(new_lines) > 1:
                path.write_text(
                    fm_lib.dumps(post) + "\n".join(new_lines),
                    encoding="utf-8",
                )
        return

    body_parts = [f"# {name}", ""]
    if facts:
        for f in facts:
            body_parts.append(f"- {f}")
    if links:
        body_parts.append("")
        body_parts.append(f"**Related:** {_wikilinks(links)}")

    meta = {
        "title":   name,
        "type":    note_type,
        "source":  source,
        "created": now.isoformat(),
        "tags":    [note_type, source],
        "links":   links,
        "status":  "approved",
    }
    _write(path, "\n".join(body_parts), meta)


def _save_user_fact(fact: dict, owner: str, source: str, now: datetime) -> None:
    text  = (fact.get("text") or "").strip()
    ftype = fact.get("type", "fact")
    links = fact.get("links", [])
    if not text or len(text) < 10:
        return

    if ftype == "preference":
        base = config.MEMORIES_DIR / "preferences"
    elif ftype in ("goal",):
        base = config.PROFILE_DIR
    else:
        base = config.MEMORIES_DIR / "facts"

    slug = _slug(text)
    ts   = now.strftime("%Y%m%d")
    path = base / f"{ts}-{slug}.md"

    if path.exists():
        return  # don't duplicate

    wl = _wikilinks(links) if links else ""
    body = f"## {ftype.capitalize()}\n\n{text}"
    if wl:
        body += f"\n\n**Related:** {wl}"

    meta = {
        "title":   text[:80],
        "type":    ftype,
        "source":  source,
        "created": now.isoformat(),
        "tags":    [ftype, "about-" + owner.lower(), source],
        "links":   links,
        "status":  "approved",
    }
    _write(path, body, meta)


def _save_task(task: dict, source: str, now: datetime) -> None:
    text   = (task.get("text") or "").strip()
    status = task.get("status", "pending")
    links  = task.get("links", [])
    if not text:
        return

    base = config.MEMORIES_DIR / "tasks"
    slug = _slug(text)
    ts   = now.strftime("%Y%m%d")
    path = base / f"{ts}-{slug}.md"

    if path.exists():
        return

    wl   = _wikilinks(links) if links else ""
    body = f"## Task\n\n{text}"
    if wl:
        body += f"\n\n**Related:** {wl}"

    meta = {
        "title":   text[:80],
        "type":    "task",
        "status":  status,
        "source":  source,
        "created": now.isoformat(),
        "tags":    ["task", status, source],
        "links":   links,
    }
    _write(path, body, meta)


def _save_event(event: dict, source: str, now: datetime) -> None:
    text  = (event.get("text") or "").strip()
    when  = event.get("when", "")
    links = event.get("links", [])
    if not text:
        return

    base = config.MEMORIES_DIR / "events"
    slug = _slug(text)
    ts   = now.strftime("%Y%m%d")
    path = base / f"{ts}-{slug}.md"

    if path.exists():
        return

    wl   = _wikilinks(links) if links else ""
    body = f"## Event\n\n{text}"
    if when:
        body += f"\n\n**When:** {when}"
    if wl:
        body += f"\n\n**Related:** {wl}"

    meta = {
        "title":   text[:80],
        "type":    "event",
        "source":  source,
        "created": now.isoformat(),
        "tags":    ["event", source],
        "links":   links,
        "status":  "approved",
    }
    _write(path, body, meta)


def _save_gmail_thread(thread: dict, now: datetime) -> None:
    subject = (thread.get("subject") or "(no subject)").strip()
    sender  = thread.get("from", "")
    snippet = thread.get("snippet", "")

    base = config.MEMORIES_DIR / "emails"
    slug = _slug(subject)
    ts   = now.strftime("%Y%m%d")
    path = base / f"{ts}-{slug}.md"

    if path.exists():
        return

    # Extract sender name for wikilink
    sender_name = re.sub(r"<.*?>", "", sender).strip().strip('"')
    links = [sender_name] if sender_name else []
    wl = _wikilinks(links)

    body = f"## Email\n\n**Subject:** {subject}\n**From:** {sender}\n\n{snippet}"
    if wl:
        body += f"\n\n**People:** {wl}"

    meta = {
        "title":   subject[:80],
        "type":    "email",
        "source":  "gmail",
        "created": now.isoformat(),
        "tags":    ["email", "gmail"],
        "links":   links,
        "status":  "approved",
    }
    _write(path, body, meta)
