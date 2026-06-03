"""Vault operations – reading, listing, and managing the markdown vault."""
from __future__ import annotations
import re
from datetime import datetime
from pathlib import Path
from typing import Iterator, List, Optional

import frontmatter  # python-frontmatter

from zara import config
from zara.memory.models import VaultNote


# ── Helpers ────────────────────────────────────────────────────────────────

WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
TAG_RE       = re.compile(r"(?:^|\s)#([\w/-]+)", re.MULTILINE)


def _ensure_dirs() -> None:
    """Create vault subdirectories if they don't exist."""
    for d in [
        config.RAW_DIR / "telegram",
        config.RAW_DIR / "chatgpt",
        config.RAW_DIR / "calendar",
        config.RAW_DIR / "imports",
        config.DAILY_DIR,
        config.PROFILE_DIR,
        config.PEOPLE_DIR,
        config.PROJECTS_DIR,
        config.MEMORIES_DIR / "tasks",
        config.MEMORIES_DIR / "decisions",
        config.MEMORIES_DIR / "events",
        config.MEMORIES_DIR / "facts",
        config.MEMORIES_DIR / "preferences",
        config.STYLE_DIR / "examples",
        config.INDEXES_DIR,
        config.AUDIT_DIR,
    ]:
        d.mkdir(parents=True, exist_ok=True)


def init_vault() -> None:
    """Ensure vault structure exists and profile is seeded."""
    _ensure_dirs()
    # Auto-seed profile files if missing or stubs (silent, no LLM calls)
    try:
        from zara.core.seed import seed_profile
        seed_profile(force=False)
    except Exception:
        pass


# ── Reading ────────────────────────────────────────────────────────────────

def read_note(path: Path) -> VaultNote:
    """Parse a markdown note into a VaultNote."""
    raw = path.read_text(encoding="utf-8")
    post = frontmatter.loads(raw)

    content_body = post.content
    links = WIKILINK_RE.findall(content_body)
    # also pull links from frontmatter "links" field if present
    fm_links = post.metadata.get("links", [])
    if isinstance(fm_links, list):
        links = list(set(links + fm_links))

    tags = post.metadata.get("tags", [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",")]
    inline_tags = TAG_RE.findall(content_body)
    tags = list(set(tags + inline_tags))

    modified = post.metadata.get("updated") or post.metadata.get("modified")
    if modified and not isinstance(modified, datetime):
        try:
            modified = datetime.fromisoformat(str(modified))
        except Exception:
            modified = None

    return VaultNote(
        path=str(path),
        title=post.metadata.get("title", path.stem),
        content=content_body,
        frontmatter=dict(post.metadata),
        links=links,
        tags=tags,
        modified=modified,
    )


def iter_notes(base: Optional[Path] = None) -> Iterator[VaultNote]:
    """Yield all .md notes under a directory (default: whole vault)."""
    root = base or config.VAULT_PATH
    for p in sorted(root.rglob("*.md")):
        # skip hidden dirs (.chroma etc.)
        if any(part.startswith(".") for part in p.parts):
            continue
        try:
            yield read_note(p)
        except Exception:
            pass


def list_note_paths(base: Optional[Path] = None) -> List[Path]:
    root = base or config.VAULT_PATH
    return [
        p for p in sorted(root.rglob("*.md"))
        if not any(part.startswith(".") for part in p.parts)
    ]


# ── Writing ────────────────────────────────────────────────────────────────

def write_note(path: Path, body: str, meta: dict) -> None:
    """Write / overwrite a note with YAML frontmatter."""
    path.parent.mkdir(parents=True, exist_ok=True)
    post = frontmatter.Post(body, **meta)
    path.write_text(frontmatter.dumps(post), encoding="utf-8")


def note_exists(path: Path) -> bool:
    return path.exists()


# ── Backlink index ─────────────────────────────────────────────────────────

def build_backlink_index(base: Optional[Path] = None) -> dict[str, list[str]]:
    """
    Returns {note_title: [list of titles that link to it]}.
    Cheap in-memory pass – used for graph expansion.
    """
    index: dict[str, list[str]] = {}
    for note in iter_notes(base):
        for link in note.links:
            index.setdefault(link, [])
            if note.title not in index[link]:
                index[link].append(note.title)
    return index


def resolve_wikilink(title: str, base: Optional[Path] = None) -> Optional[Path]:
    """Find the .md file whose stem matches the wikilink title."""
    root = base or config.VAULT_PATH
    for p in root.rglob(f"{title}.md"):
        if not any(part.startswith(".") for part in p.parts):
            return p
    # case-insensitive fallback
    title_lower = title.lower()
    for p in root.rglob("*.md"):
        if p.stem.lower() == title_lower:
            return p
    return None
