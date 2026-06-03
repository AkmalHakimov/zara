"""
Create structured markdown notes from extracted memories.
Each note gets YAML frontmatter + wikilink body.
"""
from __future__ import annotations
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from zara import config
from zara.memory.models import ExtractedMemory, MemoryType
from zara.memory.vault import write_note, note_exists

# ── Slug helper ────────────────────────────────────────────────────────────

def _slug(text: str, maxlen: int = 50) -> str:
    s = text.lower()
    s = re.sub(r"[^\w\s-]", "", s)
    s = re.sub(r"[\s_]+", "-", s).strip("-")
    return s[:maxlen]


# ── Target path per memory type ────────────────────────────────────────────

_TYPE_DIR: dict[MemoryType, Path] = {
    MemoryType.TASK:       config.MEMORIES_DIR / "tasks",
    MemoryType.DECISION:   config.MEMORIES_DIR / "decisions",
    MemoryType.EVENT:      config.MEMORIES_DIR / "events",
    MemoryType.FACT:       config.MEMORIES_DIR / "facts",
    MemoryType.PREFERENCE: config.MEMORIES_DIR / "preferences",
    MemoryType.PROJECT:    config.PROJECTS_DIR,
    MemoryType.PERSON:     config.PEOPLE_DIR,
    MemoryType.GOAL:       config.PROFILE_DIR,
    MemoryType.STYLE:      config.STYLE_DIR,
    MemoryType.NOTE:       config.MEMORIES_DIR / "facts",
}


def _target_path(memory: ExtractedMemory) -> Path:
    base = _TYPE_DIR.get(memory.type, config.MEMORIES_DIR / "facts")
    slug = _slug(memory.text)
    ts   = memory.timestamp.strftime("%Y%m%d")
    return base / f"{ts}-{slug}.md"


# ── Build note body ────────────────────────────────────────────────────────

def _wikilinks(links: list[str]) -> str:
    return " ".join(f"[[{l}]]" for l in links)


def memory_to_note(memory: ExtractedMemory, overwrite: bool = False, status: str = "approved") -> Optional[Path]:
    """
    Save an ExtractedMemory as a markdown note.
    Returns the path, or None if skipped (already exists and not overwrite).
    Pass status="pending" to enable review flow (used by API layer).
    """
    path = _target_path(memory)
    if note_exists(path) and not overwrite:
        return path  # already stored

    meta = {
        "title":      memory.text[:80],
        "type":       memory.type.value,
        "confidence": memory.confidence,
        "source":     memory.source,
        "status":     status,
        "created":    memory.timestamp.isoformat(),
        "updated":    memory.timestamp.isoformat(),
        "tags":       memory.tags + [memory.type.value],
        "links":      memory.links,
    }

    wl = _wikilinks(memory.links) if memory.links else ""
    body_parts = [f"## {memory.type.value.capitalize()}"]
    body_parts.append("")
    body_parts.append(memory.text)
    if wl:
        body_parts.append("")
        body_parts.append(f"**Related:** {wl}")
    if memory.context_snippet:
        body_parts.append("")
        body_parts.append("### Source excerpt")
        body_parts.append(f"> {memory.context_snippet}")

    body = "\n".join(body_parts)
    write_note(path, body, meta)
    return path


# ── Raw log note ───────────────────────────────────────────────────────────

def save_raw_log(text: str, source: str = "chat", subdir: str = "imports") -> Path:
    """Store the original raw input in raw/."""
    ts   = datetime.utcnow()
    slug = _slug(text[:40])
    path = config.RAW_DIR / subdir / f"{ts.strftime('%Y%m%d-%H%M%S')}-{slug}.md"
    meta = {
        "title":   f"Raw: {text[:60]}",
        "source":  source,
        "created": ts.isoformat(),
        "tags":    ["raw", source],
        "level":   "raw",
    }
    write_note(path, text, meta)
    return path


# ── Daily note ────────────────────────────────────────────────────────────

def get_or_create_daily(date: Optional[datetime] = None) -> Path:
    """Get or create today's daily note."""
    d = date or datetime.utcnow()
    fname = d.strftime("%Y-%m-%d.md")
    path  = config.DAILY_DIR / fname
    if not path.exists():
        meta = {
            "title":   d.strftime("%Y-%m-%d"),
            "created": d.isoformat(),
            "tags":    ["daily"],
        }
        write_note(path, f"# {d.strftime('%B %d, %Y')}\n", meta)
    return path
