"""
Update trusted profile sections and writing-style profile.
Called by `zara update-profile` and `zara update-style`.
"""
from __future__ import annotations
from pathlib import Path
from typing import Optional, List
from datetime import datetime

import frontmatter

from zara import config
from zara.llm import client as llm
from zara.llm import prompts
from zara.memory.vault import init_vault, list_note_paths, read_note, write_note

# ── Profile file paths ─────────────────────────────────────────────────────

PROFILE_FILES = {
    "about-me":        config.PROFILE_DIR / "about-me.md",
    "preferences":     config.PROFILE_DIR / "preferences.md",
    "goals":           config.PROFILE_DIR / "goals.md",
    "current-projects":config.PROFILE_DIR / "current-projects.md",
    "writing-style":   config.PROFILE_DIR / "writing-style.md",
}

STYLE_EVIDENCE_LOG = config.STYLE_DIR / "evidence-log.md"


# ── Helpers ────────────────────────────────────────────────────────────────

def _read_or_empty(path: Path) -> str:
    if path.exists():
        try:
            post = frontmatter.loads(path.read_text(encoding="utf-8"))
            return post.content
        except Exception:
            return path.read_text(encoding="utf-8")
    return ""


def _gather_recent_memories(limit: int = 50) -> str:
    """Collect recent extracted memory notes as evidence."""
    paths = list_note_paths(config.MEMORIES_DIR)
    paths = sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    texts = []
    for p in paths:
        try:
            note = read_note(p)
            texts.append(f"[{note.frontmatter.get('type','note')}] {note.frontmatter.get('title','')}: {note.content[:200]}")
        except Exception:
            pass
    return "\n".join(texts)


def _append_style_evidence(phrases: List[str]) -> None:
    """Append new style evidence to the evidence log."""
    STYLE_EVIDENCE_LOG.parent.mkdir(parents=True, exist_ok=True)
    ts    = datetime.utcnow().isoformat()
    lines = [f"- [{ts}] {p}" for p in phrases if p.strip()]
    existing = STYLE_EVIDENCE_LOG.read_text("utf-8") if STYLE_EVIDENCE_LOG.exists() else "# Style Evidence Log\n"
    STYLE_EVIDENCE_LOG.write_text(existing + "\n".join(lines) + "\n", encoding="utf-8")


# ── Public API ─────────────────────────────────────────────────────────────

def update_profile(
    section: str = "all",
    owner: Optional[str] = None,
    tenant_id: Optional[str] = None,
) -> dict:
    """
    Refresh one or all profile sections using recent extracted memories.
    Returns dict of {section: updated_path}.
    tenant_id is accepted for forward-compatibility but not used by the
    legacy vault path.
    """
    init_vault()
    owner  = owner or config.OWNER_NAME
    evidence = _gather_recent_memories()
    results  = {}

    sections = (
        list(PROFILE_FILES.keys()) if section == "all"
        else [section]
    )
    # style is handled separately
    sections = [s for s in sections if s != "writing-style"]

    for sec in sections:
        path = PROFILE_FILES.get(sec)
        if not path:
            continue
        current = _read_or_empty(path)
        system  = prompts.PROFILE_UPDATE_SYSTEM.format(section=sec, owner=owner)
        user    = prompts.PROFILE_UPDATE_USER.format(
            section=sec, current=current or "(empty)", evidence=evidence
        )
        updated_body = llm.chat(system, user)
        meta = {
            "title":   sec.replace("-", " ").title(),
            "updated": datetime.utcnow().isoformat(),
            "tags":    ["profile", sec],
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        write_note(path, updated_body, meta)
        results[sec] = str(path)

    return results


def update_style(
    evidence_phrases: Optional[List[str]] = None,
    owner: Optional[str] = None,
    tenant_id: Optional[str] = None,
) -> str:
    """
    Update writing-style profile.
    If evidence_phrases provided, append them first.
    Returns path of updated file.
    """
    init_vault()
    owner = owner or config.OWNER_NAME

    if evidence_phrases:
        _append_style_evidence(evidence_phrases)

    # Gather evidence from log
    evidence = _read_or_empty(STYLE_EVIDENCE_LOG)
    if not evidence.strip():
        return str(PROFILE_FILES["writing-style"])

    path    = PROFILE_FILES["writing-style"]
    current = _read_or_empty(path)
    system  = prompts.STYLE_UPDATE_SYSTEM
    user    = prompts.STYLE_UPDATE_USER.format(
        current=current or "(empty)", evidence=evidence
    )
    updated_body = llm.chat(system, user)
    meta = {
        "title":   "Writing Style",
        "updated": datetime.utcnow().isoformat(),
        "tags":    ["profile", "style"],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    write_note(path, updated_body, meta)
    return str(path)


def append_style_evidence(phrases: List[str]) -> None:
    """Public helper to log style phrases without triggering a full update."""
    _append_style_evidence(phrases)
