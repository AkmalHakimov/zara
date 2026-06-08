"""
Local graph operations: wikilink resolution, backlink index, graph expansion.
No external graph DB needed for MVP – operates on the vault file system.
"""
from __future__ import annotations
import os
from pathlib import Path
from typing import List, Optional, Set

from zara import config
from zara.memory.vault import (
    build_backlink_index,
    resolve_wikilink,
    read_note,
    iter_notes,
)
from zara.memory.models import VaultNote


def expand_graph(
    seed_paths: List[Path],
    depth: int = 1,
    max_nodes: int = 5,
    base: Optional[Path] = None,
) -> List[VaultNote]:
    """
    Starting from seed_paths, follow [[wikilinks]] outward up to `depth` hops.
    Returns expanded notes (excluding seeds), capped at max_nodes.
    """
    if base is None and seed_paths:
        common_parent = Path(
            os.path.commonpath([str(path.parent) for path in seed_paths])
        )
        base = common_parent.parent if common_parent.name in {
            "people", "projects", "memories", "tasks", "decisions", "events"
        } else common_parent

    visited: Set[str] = {str(p) for p in seed_paths}
    frontier: List[Path] = list(seed_paths)
    expanded: List[VaultNote] = []

    for _ in range(depth):
        if len(expanded) >= max_nodes:
            break
        next_frontier: List[Path] = []
        for path in frontier:
            if len(expanded) >= max_nodes:
                break
            try:
                note = read_note(path)
            except Exception:
                continue
            for link in note.links:
                if len(expanded) >= max_nodes:
                    break
                resolved = resolve_wikilink(link, base=base)
                if resolved and str(resolved) not in visited:
                    visited.add(str(resolved))
                    next_frontier.append(resolved)
                    try:
                        expanded.append(read_note(resolved))
                    except Exception:
                        pass
        frontier = next_frontier

    return expanded


def get_backlinks(title: str) -> List[str]:
    """Return list of note titles that link to `title`."""
    index = build_backlink_index()
    return index.get(title, [])


def notes_for_titles(titles: List[str]) -> List[VaultNote]:
    """Resolve wikilink titles to VaultNotes."""
    notes = []
    for t in titles:
        p = resolve_wikilink(t)
        if p:
            try:
                notes.append(read_note(p))
            except Exception:
                pass
    return notes


def print_graph_summary() -> str:
    """Return a text summary of vault graph statistics."""
    total = 0
    link_count = 0
    tag_set: set = set()
    backlinks = build_backlink_index()

    for note in iter_notes():
        total += 1
        link_count += len(note.links)
        tag_set.update(note.tags)

    lines = [
        f"Vault graph summary",
        f"  Notes     : {total}",
        f"  Links     : {link_count}",
        f"  Unique tags: {len(tag_set)}",
        f"  Linked nodes: {len(backlinks)}",
    ]
    return "\n".join(lines)
